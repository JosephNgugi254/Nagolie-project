# routes/salary.py
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
from decimal import Decimal
from collections import defaultdict
from app import db
from app.models import User, StaffSalarySetting, SalaryAdvanceRequest, SalaryTransaction, PrivateMessage
from app.utils.decorators import role_required, role_or_username_required
from app.utils.security import log_audit
import logging
import os

logger = logging.getLogger(__name__)

salary_bp = Blueprint('salary', __name__, url_prefix='/api/salary')

PRIMARY_DIRECTOR_USERNAMES = [u.strip() for u in os.environ.get('PRIMARY_DIRECTOR_USERNAMES', 'Director').split(',') if u.strip()]  

def _get_primary_directors():
    """Return only the top-level Director account(s).

    Excludes deputy directors (e.g. Millicent) who share the 'director'
    role but should not receive operational notifications.
    """
    lowered = [u.lower() for u in PRIMARY_DIRECTOR_USERNAMES]
    return (
        User.query
        .filter(User.role == 'director')
        .filter(db.func.lower(User.username).in_(lowered))
        .all()
    )



# ---------------------------------------------------------------------------
# Acting-HR override (Annie) — same pattern used elsewhere in the app
# ---------------------------------------------------------------------------
ACTING_HR_USERNAMES = ['Annie']


def _is_acting_hr(user):
    """True when the given user is the acting-HR (Annie)."""
    return user is not None and (user.username or '') in ACTING_HR_USERNAMES


def _is_self(target_user_id, current_user_id):
    """True when an action would target the acting user's own account."""
    try:
        return int(target_user_id) == int(current_user_id)
    except (TypeError, ValueError):
        return False


def get_current_month():
    return datetime.utcnow().strftime('%Y-%m')


def get_staff_roles():
    return ['head_of_it', 'client_relations_officer', 'valuer', 'secretary', 'hr_manager']


def is_staff(user):
    return user.role in get_staff_roles()


# ---------- Salary resolution & breakdown helpers ----------

def resolve_salary_setting(user_id, month):
    """Return the salary setting effective for `month`.

    If no setting exists exactly for `month`, falls back to the most recent
    setting on or before `month`. This is what makes salaries persist from
    month to month without the director having to re-enter them.
    """
    setting = StaffSalarySetting.query.filter_by(user_id=user_id, month=month).first()
    if setting:
        return setting
    return (
        StaffSalarySetting.query
        .filter(StaffSalarySetting.user_id == user_id)
        .filter(StaffSalarySetting.month <= month)
        .order_by(StaffSalarySetting.month.desc())
        .first()
    )


def _month_iter(start_month, end_month):
    """Yield 'YYYY-MM' strings from start to end inclusive."""
    y, m = map(int, start_month.split('-'))
    ey, em = map(int, end_month.split('-'))
    while (y, m) <= (ey, em):
        yield f"{y:04d}-{m:02d}"
        m += 1
        if m > 12:
            m = 1
            y += 1


# ---------------------------------------------------------------------------
# FIFO payment allocation helpers
#
# Salary payments are applied OLDEST-MONTH-FIRST. A 35,000 payment made in
# October while June–September are still short will first clear June, then
# July, then August, then September, and only the remainder touches October.
# This matches real-world expectations for arrears.
# ---------------------------------------------------------------------------

def _collect_salary_and_txns(user_id, settings, transactions):
    """Normalize settings and transactions to sorted, user-filtered lists."""
    if settings is None:
        settings = (
            StaffSalarySetting.query
            .filter_by(user_id=user_id)
            .order_by(StaffSalarySetting.month)
            .all()
        )
    else:
        settings = sorted(
            [s for s in settings if s.user_id == user_id],
            key=lambda s: s.month,
        )

    if transactions is None:
        transactions = SalaryTransaction.query.filter_by(user_id=user_id).all()
    else:
        transactions = [t for t in transactions if t.user_id == user_id]

    return settings, transactions


def _fifo_allocate(settings, transactions, target_month):
    """
    Distribute all payments FIFO against the salary schedule up to target_month.

    Returns a dict:
        months             : ['YYYY-MM', ...] from first activity → target_month
        salary_by_month    : {month: Decimal}
        paid_by_month      : {month: Decimal}  — FIFO-allocated paid amount
        advances_by_month  : {month: Decimal}  — advances tagged to that month
                                                  (reporting concern; allocation
                                                   itself is still FIFO)
        overpayment        : Decimal           — payments beyond total salary owed
    """
    zero = Decimal('0')

    candidate_months = [s.month for s in settings] + [t.month for t in transactions]
    if not candidate_months:
        return None

    start_month = min(candidate_months)
    if start_month > target_month:
        return None

    def salary_for(m):
        applicable = [s for s in settings if s.month <= m]
        return applicable[-1].salary_amount if applicable else zero

    months = list(_month_iter(start_month, target_month))
    salary_by_month = {m: salary_for(m) for m in months}
    remaining_by_month = {m: salary_by_month[m] for m in months}

    paid_by_month = defaultdict(lambda: zero)
    advances_by_month = defaultdict(lambda: zero)

    # Chronological order: when the payment was actually made.
    # Fallback to tagged month if created_at is missing, so we don't lose ordering.
    sorted_txns = sorted(
        transactions,
        key=lambda t: (t.created_at or datetime.min, t.month or ''),
    )

    overpayment = zero

    for t in sorted_txns:
        amt = t.amount or zero
        if amt <= zero:
            continue

        # Advances are REPORTED against their tagged month, but their
        # allocation still cascades FIFO like any other payment.
        if t.transaction_type == 'advance':
            advances_by_month[t.month] += amt

        # Cascade: oldest unpaid month first
        for m in months:
            if amt <= zero:
                break
            owed = remaining_by_month[m]
            if owed <= zero:
                continue
            applied = min(amt, owed)
            paid_by_month[m] += applied
            remaining_by_month[m] -= applied
            amt -= applied

        # Leftover after clearing all owed salary → overpayment / credit
        if amt > zero:
            overpayment += amt

    return {
        'months':            months,
        'salary_by_month':   salary_by_month,
        'paid_by_month':     paid_by_month,
        'advances_by_month': advances_by_month,
        'overpayment':       overpayment,
    }


def compute_staff_breakdown(user_id, target_month, settings=None, transactions=None):
    """Salary breakdown for one staff member up to `target_month` inclusive.

    Payments are applied FIFO (oldest unpaid month first), so an arrears-clearing
    payment made in a later month settles earlier shortfalls before touching
    the current month.
    """
    zero = Decimal('0')
    empty = {
        'current_salary': 0.0, 'current_advances': 0.0, 'current_paid': 0.0,
        'current_balance': 0.0, 'previous_balance': 0.0,
        'total_owed': 0.0, 'total_paid': 0.0, 'total_due': 0.0,
    }

    settings, transactions = _collect_salary_and_txns(user_id, settings, transactions)
    if not settings and not transactions:
        return empty

    state = _fifo_allocate(settings, transactions, target_month)
    if state is None or not state['months']:
        return empty

    months            = state['months']
    salary_by_month   = state['salary_by_month']
    paid_by_month     = state['paid_by_month']
    advances_by_month = state['advances_by_month']

    current_salary   = salary_by_month.get(target_month, zero)
    current_paid     = paid_by_month.get(target_month, zero)
    current_advances = advances_by_month.get(target_month, zero)

    previous_owed = sum((salary_by_month[m] for m in months if m < target_month), zero)
    previous_paid = sum((paid_by_month[m]   for m in months if m < target_month), zero)

    total_owed = sum((salary_by_month[m] for m in months), zero)
    total_paid = sum((paid_by_month[m]   for m in months), zero)

    return {
        'current_salary':   float(current_salary),
        'current_advances': float(current_advances),
        'current_paid':     float(current_paid),
        'current_balance':  float(current_salary - current_paid),
        'previous_balance': float(previous_owed - previous_paid),
        'total_owed':       float(total_owed),
        'total_paid':       float(total_paid),
        'total_due':        float(total_owed - total_paid),
    }


def compute_monthly_breakdown(user_id, target_month, settings=None, transactions=None):
    """Per-month salary/paid/balance list from first activity up to target_month.

    `paid` is FIFO-allocated, so earlier months get settled before later ones.
    """
    settings, transactions = _collect_salary_and_txns(user_id, settings, transactions)
    if not settings and not transactions:
        return []

    state = _fifo_allocate(settings, transactions, target_month)
    if state is None:
        return []

    months            = state['months']
    salary_by_month   = state['salary_by_month']
    paid_by_month     = state['paid_by_month']
    advances_by_month = state['advances_by_month']

    result = []
    running_balance = Decimal('0')
    for m in months:
        salary = salary_by_month.get(m, Decimal('0'))
        paid   = paid_by_month.get(m, Decimal('0'))
        adv    = advances_by_month.get(m, Decimal('0'))
        balance = salary - paid
        running_balance += balance
        result.append({
            'month':           m,
            'salary':          float(salary),
            'advances':        float(adv),
            'paid':            float(paid),
            'balance':         float(balance),
            'running_balance': float(running_balance),
        })
    return result

# ---------------------------------------------------------------------------
# Staff salary settings
#   • GET  → director, hr_manager, Annie   (read-only for Annie)
#   • POST → director, hr_manager ONLY     (Annie CANNOT edit salaries)
# ---------------------------------------------------------------------------

@salary_bp.route('/staff-settings', methods=['GET'])
@jwt_required()
@role_or_username_required(
    allowed_roles=['director', 'hr_manager'],
    allowed_usernames=ACTING_HR_USERNAMES,
)
def get_staff_settings():
    """Staff with effective salary + full breakdown for a month + totals."""
    try:
        month = request.args.get('month', get_current_month())
        staff_users = User.query.filter(User.role.in_(get_staff_roles())).filter(User.payroll_excluded == False) .all()

        all_settings = StaffSalarySetting.query.all()
        all_txns = SalaryTransaction.query.all()

        result = []
        totals = {
            'current_salary': 0.0, 'current_paid': 0.0, 'current_balance': 0.0,
            'previous_balance': 0.0, 'total_due': 0.0,
        }

        for u in staff_users:
            breakdown = compute_staff_breakdown(
                u.id, month, settings=all_settings, transactions=all_txns
            )
            month_setting = next(
                (s for s in all_settings if s.user_id == u.id and s.month == month),
                None
            )
            result.append({
                'user_id': u.id,
                'username': u.username,
                'role': u.role,
                'month': month,
                'salary_amount': breakdown['current_salary'],
                'setting_id': month_setting.id if month_setting else None,
                'has_month_setting': month_setting is not None,
                'current_paid': breakdown['current_paid'],
                'current_balance': breakdown['current_balance'],
                'previous_balance': breakdown['previous_balance'],
                'total_due': breakdown['total_due'],
            })
            totals['current_salary']   += breakdown['current_salary']
            totals['current_paid']     += breakdown['current_paid']
            totals['current_balance']  += breakdown['current_balance']
            totals['previous_balance'] += breakdown['previous_balance']
            totals['total_due']        += breakdown['total_due']

        return jsonify({'staff': result, 'totals': totals, 'month': month}), 200
    except Exception as e:
        logger.error(f"Error in get_staff_settings: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


@salary_bp.route('/staff-settings', methods=['POST'])
@jwt_required()
@role_or_username_required(
    allowed_roles=['director', 'hr_manager'],
    allowed_usernames=ACTING_HR_USERNAMES,
)
def set_staff_salary():
    """Create/update the salary setting for a specific month.

    Editing salaries is strictly director / hr_manager.
    Annie (acting HR) has read-only access to the salaries tab.
    """
    try:
        data = request.json
        user_id = data.get('user_id')
        month = data.get('month', get_current_month())
        salary_amount = Decimal(str(data.get('salary_amount', 0)))

        if not user_id or salary_amount < 0:
            return jsonify({'error': 'Invalid data'}), 400

        target = User.query.get(user_id)                   # ← ADD
        if not target:
            return jsonify({'error': 'User not found'}), 404
        if target.payroll_excluded:                        # ← ADD
            return jsonify({'error': f'{target.username} is not on the payroll'}), 409

        setting = StaffSalarySetting.query.filter_by(user_id=user_id, month=month).first()
        if setting:
            setting.salary_amount = salary_amount
            setting.updated_at = datetime.utcnow()
        else:
            setting = StaffSalarySetting(user_id=user_id, month=month, salary_amount=salary_amount)
            db.session.add(setting)
        db.session.commit()

        log_audit('salary_setting_updated', 'staff_salary_setting', setting.id, {
            'user_id': user_id, 'month': month, 'salary_amount': float(salary_amount)
        })
        return jsonify({'success': True, 'setting': {
            'user_id': user_id, 'month': month, 'salary_amount': float(salary_amount)
        }}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error in set_staff_salary: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


# ---------------------------------------------------------------------------
# Advance requests
#   • GET   /advance-requests           → staff see own; director/hr/Annie see ALL
#   • POST  /advance-requests           → any staff can create
#   • PUT   /<id>/process               → director, hr_manager ONLY (Annie blocked)
#   • POST  /<id>/pay                   → director + Annie (Annie can't pay her own)
# ---------------------------------------------------------------------------

@salary_bp.route('/advance-requests', methods=['GET'])
@jwt_required()
def get_advance_requests():
    try:
        user_id = int(get_jwt_identity())
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404

        # Directors, HR managers, and acting-HR (Annie) see everything.
        if user.role in ['director', 'hr_manager'] or _is_acting_hr(user):
            requests = (
                SalaryAdvanceRequest.query
                .join(User, SalaryAdvanceRequest.user_id == User.id)
                .filter(User.payroll_excluded == False)   # ← ADD
                .order_by(SalaryAdvanceRequest.requested_at.desc())
                .all()
            )
        else:
            requests = (
                SalaryAdvanceRequest.query
                .filter_by(user_id=user_id)
                .order_by(SalaryAdvanceRequest.requested_at.desc())
                .all()
            )

        result = [r.to_dict() for r in requests]
        return jsonify(result), 200
    except Exception as e:
        logger.error(f"Error in get_advance_requests: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


@salary_bp.route('/advance-requests', methods=['POST'])
@jwt_required()
def create_advance_request():
    try:
        user_id = int(get_jwt_identity())
        user = User.query.get(user_id)
        if not user or not is_staff(user):
            return jsonify({'error': 'Only staff can request advances'}), 403
        if user.payroll_excluded:                         # ← ADD
            return jsonify({'error': 'You are not on the payroll'}), 403

        data = request.json
        amount = Decimal(str(data.get('amount', 0)))
        note = data.get('note', '').strip()

        if amount <= 0 or amount > 5000:
            return jsonify({'error': 'Amount must be between 1 and 5000 KES'}), 400
        if not note:
            return jsonify({'error': 'Note is required'}), 400

        month = data.get('month', get_current_month())
        existing = SalaryAdvanceRequest.query.filter_by(
            user_id=user_id, month=month, status='pending'
        ).first()
        if existing:
            return jsonify({'error': 'You already have a pending request for this month'}), 400

        req = SalaryAdvanceRequest(
            user_id=user_id,
            amount=amount,
            note=note,
            month=month,
            status='pending'
        )
        db.session.add(req)
        db.session.flush()

        # Notify the primary Director 
        directors = _get_primary_directors()                      
        for director in directors:
            msg = PrivateMessage(
                sender_id=user_id,
                recipient_id=director.id,
                content=f"New salary advance request from {user.username} for KES {amount:.2f}.\n Note: {note}",
                status='sent'
            )
            db.session.add(msg)

        db.session.commit()

        log_audit('advance_request_created', 'salary_advance_request', req.id, {
            'user_id': user_id, 'amount': float(amount), 'month': month
        })

        return jsonify({'success': True, 'request': req.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error in create_advance_request: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


@salary_bp.route('/advance-requests/<int:request_id>/process', methods=['PUT'])
@jwt_required()
@role_required(['director', 'hr_manager'])          # ← Annie CANNOT approve/reject
def process_advance_request(request_id):
    try:
        data = request.json
        action = data.get('action')
        reason = data.get('reason', '')

        req = SalaryAdvanceRequest.query.get(request_id)
        if not req:
            return jsonify({'error': 'Request not found'}), 404
        if req.status != 'pending':
            return jsonify({'error': 'Request already processed'}), 400

        target_user = User.query.get(req.user_id)          # ← ADD
        if target_user and target_user.payroll_excluded:   # ← ADD
            return jsonify({'error': 'Target user is not on the payroll'}), 409

        director_id = int(get_jwt_identity())
        director = User.query.get(director_id)
        staff = User.query.get(req.user_id)

        if action == 'reject':
            req.status = 'rejected'
            req.rejected_reason = reason
            req.processed_at = datetime.utcnow()
            db.session.commit()

            if director and staff:
                msg_content = (
                    f"❌ Your salary advance request of KES {req.amount:.2f} for {req.month} "
                    f"has been rejected.\nReason: {reason}"
                )
                msg = PrivateMessage(
                    sender_id=director.id,
                    recipient_id=staff.id,
                    content=msg_content,
                    status='sent'
                )
                db.session.add(msg)
                db.session.commit()

            log_audit('advance_request_rejected', 'salary_advance_request', req.id, {'user_id': req.user_id})
            return jsonify({'success': True, 'status': 'rejected'}), 200

        elif action == 'approve':
            req.status = 'approved'
            req.processed_at = datetime.utcnow()
            db.session.commit()

            if director and staff:
                msg_content = (
                    f"✅ Your salary advance request of KES {req.amount:.2f} for {req.month} "
                    f"has been approved. Please wait for payment processing."
                )
                msg = PrivateMessage(
                    sender_id=director.id,
                    recipient_id=staff.id,
                    content=msg_content,
                    status='sent'
                )
                db.session.add(msg)
                db.session.commit()

            log_audit('advance_request_approved', 'salary_advance_request', req.id, {'user_id': req.user_id})
            return jsonify({'success': True, 'status': 'approved'}), 200

        else:
            return jsonify({'error': 'Invalid action'}), 400
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error in process_advance_request: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


@salary_bp.route('/advance-requests/<int:request_id>/pay', methods=['POST'])
@jwt_required()
@role_or_username_required(
    allowed_roles=['director'],
    allowed_usernames=ACTING_HR_USERNAMES,          # ← Annie CAN pay advances
)
def pay_advance_request(request_id):
    """Director and acting-HR (Annie) can pay approved advances.

    Annie may NOT pay her own advance — server-enforced.
    """
    try:
        current_user_id = int(get_jwt_identity())
        me = User.query.get(current_user_id)

        data = request.json
        mpesa_ref = data.get('mpesa_reference', '').strip()
        payment_method = data.get('payment_method', 'mpesa')
        notes = data.get('notes', '')

        req = SalaryAdvanceRequest.query.get(request_id)
        if not req:
            return jsonify({'error': 'Request not found'}), 404
        if req.status != 'approved':
            return jsonify({'error': 'Request must be approved before payment'}), 400

        target_user = User.query.get(req.user_id)          # ← ADD
        if target_user and target_user.payroll_excluded:   # ← ADD
            return jsonify({'error': 'Target user is not on the payroll'}), 409

        # Acting-HR (Annie) must not pay her own advance.
        if _is_acting_hr(me) and _is_self(req.user_id, current_user_id):
            return jsonify({'error': 'You cannot process payment for your own advance'}), 403

        txn = SalaryTransaction(
            user_id=req.user_id,
            month=req.month,
            amount=req.amount,
            transaction_type='advance',
            reference=mpesa_ref if payment_method == 'mpesa' else None,
            payment_method=payment_method,
            notes=notes,
            created_by=current_user_id,
            advance_request_id=req.id
        )
        db.session.add(txn)

        req.status = 'paid'
        req.mpesa_reference = mpesa_ref
        req.payment_method = payment_method
        req.processed_at = datetime.utcnow()

        db.session.commit()

        log_audit('advance_request_paid', 'salary_advance_request', req.id, {
            'amount': float(req.amount), 'reference': mpesa_ref
        })

        return jsonify({'success': True, 'transaction': txn.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error in pay_advance_request: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


# ---------------------------------------------------------------------------
# Direct salary payment
#   • director → can pay anyone
#   • Annie    → can pay anyone EXCEPT herself (server-enforced)
# ---------------------------------------------------------------------------

@salary_bp.route('/salary-payment', methods=['POST'])
@jwt_required()
@role_or_username_required(
    allowed_roles=['director'],
    allowed_usernames=ACTING_HR_USERNAMES,
)
def record_salary_payment():
    try:
        current_user_id = int(get_jwt_identity())
        me = User.query.get(current_user_id)

        data = request.json
        user_id = data.get('user_id')
        month = data.get('month', get_current_month())
        amount = Decimal(str(data.get('amount', 0)))
        payment_method = data.get('payment_method', 'cash')
        reference = data.get('reference', '')
        notes = data.get('notes', '')

        if not user_id or amount <= 0:
            return jsonify({'error': 'Invalid data'}), 400

        target_user = User.query.get(user_id)              # ← ADD
        if target_user and target_user.payroll_excluded:   # ← ADD
            return jsonify({'error': 'Target user is not on the payroll'}), 409

        # Acting-HR (Annie) must not pay herself.
        if _is_acting_hr(me) and _is_self(user_id, current_user_id):
            return jsonify({'error': 'You cannot record a salary payment for yourself'}), 403

        setting = resolve_salary_setting(user_id, month)
        if not setting:
            return jsonify({'error': 'No salary has been set for this staff yet. Please set a salary first.'}), 400

        txn = SalaryTransaction(
            user_id=user_id,
            month=month,
            amount=amount,
            transaction_type='salary_payment',
            reference=reference,
            payment_method=payment_method,
            notes=notes,
            created_by=current_user_id
        )
        db.session.add(txn)
        db.session.commit()

        log_audit('salary_payment_recorded', 'salary_transaction', txn.id, {
            'user_id': user_id, 'amount': float(amount), 'month': month
        })

        return jsonify({'success': True, 'transaction': txn.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error in record_salary_payment: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


# ---------------------------------------------------------------------------
# Staff self-service stats
# ---------------------------------------------------------------------------

@salary_bp.route('/my-stats', methods=['GET'])
@jwt_required()
def my_salary_stats():
    try:
        user_id = int(get_jwt_identity())
        user = User.query.get(user_id)
        if not user or not is_staff(user):
            return jsonify({'error': 'Only staff can view their salary stats'}), 403
        if user.payroll_excluded:                          # ← ADD
            return jsonify({
                'month': get_current_month(),
                'total_salary': 0, 'total_advances': 0, 'total_paid': 0,
                'balance': 0, 'previous_balance': 0, 'total_due': 0,
                'total_paid_all_time': 0, 'total_owed_all_time': 0,
                'monthly_breakdown': [], 'previous_months': [],
                'current_month_row': None, 'pending_requests': [],
                'transactions': [],
            }), 200

        month = request.args.get('month', get_current_month())
        breakdown = compute_staff_breakdown(user_id, month)
        monthly = compute_monthly_breakdown(user_id, month)

        previous_months = [m for m in monthly if m['month'] < month]
        current_month_row = next((m for m in monthly if m['month'] == month), None)

        all_transactions = (
            SalaryTransaction.query
            .filter_by(user_id=user_id)
            .order_by(SalaryTransaction.created_at.desc())
            .all()
        )
        pending_requests = SalaryAdvanceRequest.query.filter_by(
            user_id=user_id, month=month, status='pending'
        ).all()

        return jsonify({
            'month': month,
            'total_salary':   breakdown['current_salary'],
            'total_advances': breakdown['current_advances'],
            'total_paid':     breakdown['current_paid'],
            'balance':        breakdown['current_balance'],
            'previous_balance':    breakdown['previous_balance'],
            'total_due':           breakdown['total_due'],
            'total_paid_all_time': breakdown['total_paid'],
            'total_owed_all_time': breakdown['total_owed'],
            'monthly_breakdown':   monthly,
            'previous_months':     previous_months,
            'current_month_row':   current_month_row,
            'pending_requests': [
                {'id': r.id, 'amount': float(r.amount), 'note': r.note,
                 'requested_at': r.requested_at.isoformat()}
                for r in pending_requests
            ],
            'transactions': [t.to_dict() for t in all_transactions],
        }), 200
    except Exception as e:
        logger.error(f"Error in my_salary_stats: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


# ---------------------------------------------------------------------------
# Staff report PDF data (director, hr_manager, Annie)
# ---------------------------------------------------------------------------

@salary_bp.route('/staff-report/<int:user_id>', methods=['GET'])
@jwt_required()
@role_or_username_required(
    allowed_roles=['director', 'hr_manager'],
    allowed_usernames=ACTING_HR_USERNAMES,
)
def get_staff_report_data(user_id):
    try:
        month = request.args.get('month', get_current_month())
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        if user.payroll_excluded:                          # ← ADD
            return jsonify({'error': 'User is not on the payroll'}), 409

        setting = resolve_salary_setting(user_id, month)
        total_salary = Decimal(setting.salary_amount) if setting else Decimal('0')

        transactions = SalaryTransaction.query.filter_by(user_id=user_id, month=month).all()
        advances = [t for t in transactions if t.transaction_type == 'advance']
        salary_payments = [t for t in transactions if t.transaction_type == 'salary_payment']
        total_advances = sum((t.amount for t in advances), Decimal('0'))
        total_paid = sum((t.amount for t in transactions), Decimal('0'))
        balance = total_salary - total_paid

        data = {
            'user': user.username,
            'role': user.role,
            'month': month,
            'total_salary': float(total_salary),
            'total_advances': float(total_advances),
            'total_salary_paid': float(sum((t.amount for t in salary_payments), Decimal('0'))),
            'total_paid': float(total_paid),
            'balance': float(balance),
            'advances': [
                {'amount': float(t.amount), 'date': t.created_at.isoformat(),
                 'reference': t.reference, 'payment_method': t.payment_method}
                for t in advances
            ],
            'salary_payments': [
                {'amount': float(t.amount), 'date': t.created_at.isoformat(),
                 'reference': t.reference, 'payment_method': t.payment_method}
                for t in salary_payments
            ],
        }
        return jsonify(data), 200
    except Exception as e:
        logger.error(f"Error in get_staff_report_data: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


# ---------------------------------------------------------------------------
# Transactions listing (director, hr_manager, Annie)
#   Annie sees EVERYTHING, including her own rows.
# ---------------------------------------------------------------------------

@salary_bp.route('/transactions', methods=['GET'])
@jwt_required()
@role_or_username_required(
    allowed_roles=['director', 'hr_manager'],
    allowed_usernames=ACTING_HR_USERNAMES,
)
def get_salary_transactions():
    """
    Get all salary transactions with optional filters.
    Query params:
        - user_id (int): filter by specific staff
        - month (str): filter by month (YYYY-MM)
        - start_date (str): filter by creation date >=
        - end_date (str): filter by creation date <=
        - search (str): search by staff username
    """
    try:
        user_id = request.args.get('user_id', type=int)
        month = request.args.get('month')
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        search = request.args.get('search', '').strip()

        query = (
            SalaryTransaction.query
            .join(User, SalaryTransaction.user_id == User.id)
            .filter(User.payroll_excluded == False)        # ← ADD
        )

        if user_id:
            query = query.filter(SalaryTransaction.user_id == user_id)
        if month:
            query = query.filter(SalaryTransaction.month == month)
        if start_date:
            query = query.filter(SalaryTransaction.created_at >= start_date)
        if end_date:
            query = query.filter(SalaryTransaction.created_at <= end_date)
        if search:
            query = query.filter(User.username.ilike(f'%{search}%'))

        transactions = query.order_by(SalaryTransaction.created_at.desc()).all()
        return jsonify([t.to_dict() for t in transactions]), 200
    except Exception as e:
        logger.error(f"Error in get_salary_transactions: {str(e)}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500