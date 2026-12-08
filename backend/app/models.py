from datetime import datetime, timedelta
from decimal import Decimal
from app import db
from werkzeug.security import generate_password_hash, check_password_hash

class User(db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), default='admin') # admin, investor, staff
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=True)   
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    profile_picture = db.Column(db.Text, nullable=True)  # base64 encoded image data
    payroll_excluded = db.Column( db.Boolean,nullable=False,default=False,server_default='0')

    last_seen = db.Column(db.DateTime, nullable=True) 

    # To enable fingerprint biometric
    fingerprint_enabled = db.Column(db.Boolean, default=False)
    fingerprint_credential = db.Column(db.Text)  # store credential ID
    webauthn_credential_id = db.Column(db.String(255), nullable=True, unique=True)
    webauthn_public_key = db.Column(db.LargeBinary, nullable=True)
    webauthn_sign_count = db.Column(db.Integer, default=0)
    webauthn_transports = db.Column(db.JSON, nullable=True)  # stores list of strings

    first_name  = db.Column(db.String(80), nullable=True)
    last_name   = db.Column(db.String(80), nullable=True)
    phone       = db.Column(db.String(20), nullable=True)
    national_id = db.Column(db.String(20), nullable=True, unique=True)

    default_branch = db.Column(db.String(20), default='all')  # 'all', 'isinya', 'emarti'

    role_obj = db.relationship('Role', back_populates='users', foreign_keys=[role_id])

    
    # investor role relationship
    investor_profile = db.relationship('Investor',back_populates='user',uselist=False,overlaps="investor,investor_user")    
    investor = db.relationship('Investor',foreign_keys='Investor.user_id',back_populates='user',uselist=False,overlaps="investor_profile,investor_user")
    sent_messages = db.relationship('PrivateMessage', foreign_keys='PrivateMessage.sender_id', back_populates='sender', lazy='dynamic')
    received_messages = db.relationship('PrivateMessage', foreign_keys='PrivateMessage.recipient_id', back_populates='recipient', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def update_username(self, new_username):
        """Safely update username with validation"""
        if new_username and new_username != self.username:
            # Check if username already exists
            existing_user = User.query.filter_by(username=new_username).first()
            if existing_user and existing_user.id != self.id:
                raise ValueError("Username already exists")
            self.username = new_username
    
    def update_password(self, current_password, new_password):
        """Update password with current password verification"""
        if not self.check_password(current_password):
            raise ValueError("Current password is incorrect")
        self.set_password(new_password)
    
    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'role': self.role,
            'created_at': self.created_at.isoformat(),
            'profile_picture': self.profile_picture,
            'webauthn_credential_id': self.webauthn_credential_id,
            'webauthn_enabled': bool(self.webauthn_credential_id),
        }

class Staff(db.Model):
    __tablename__ = 'staff'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    staff_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    department = db.Column(db.String(100))
    position = db.Column(db.String(100))
    employment_status = db.Column(db.String(20), default='Active')
    date_joined = db.Column(db.Date, default=datetime.utcnow().date)
    photo_url = db.Column(db.String(255), nullable=True)
    additional_responsibility = db.Column(db.String(100), nullable=True)
    user = db.relationship('User', backref='staff_profile', uselist=False)

    def to_dict(self, public=True):
        data = {
            'staff_number': self.staff_number,
            'full_name': f"{self.user.first_name} {self.user.last_name}" if self.user else None,
            'department': self.department,
            'position': self.position,
            'additional_responsibility': self.additional_responsibility,
            'employment_status': self.employment_status,
            'date_joined': self.date_joined.isoformat(),
            'photo_url': self.photo_url,
        }
        if not public:
            data['email'] = self.user.email
            data['phone'] = self.user.phone
            data['national_id'] = self.user.national_id
        return data
    
class WebauthnChallenge(db.Model):
    __tablename__ = 'webauthn_challenges'
    token = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    challenge = db.Column(db.String(256), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)

class Client(db.Model):
    __tablename__ = 'clients'
    
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    phone_number = db.Column(db.String(20), nullable=False, index=True)
    id_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120))
    location = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    next_of_kin_name         = db.Column(db.String(120), nullable=True)
    next_of_kin_id           = db.Column(db.String(20),  nullable=True)
    next_of_kin_relationship = db.Column(db.String(50),  nullable=True)
    next_of_kin_phone        = db.Column(db.String(20),  nullable=True)

    # Relationships
    loans = db.relationship('Loan', backref='client', lazy='dynamic', cascade='all, delete-orphan')
    livestock = db.relationship('Livestock', backref='client', lazy='dynamic', cascade='all, delete-orphan')
    
    def to_dict(self):
        return {
            'id': self.id,
            'full_name': self.full_name,
            'phone_number': self.phone_number,
            'id_number': self.id_number,
            'email': self.email,
            'location': self.location,
            
            'next_of_kin_name':         self.next_of_kin_name,
            'next_of_kin_id':           self.next_of_kin_id,
            'next_of_kin_relationship': self.next_of_kin_relationship,
            'next_of_kin_phone':        self.next_of_kin_phone,
            'created_at': self.created_at.isoformat()
        }
    
class Livestock(db.Model):
    __tablename__ = 'livestock'

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=True)
    investor_id = db.Column(db.Integer, db.ForeignKey('investors.id'), nullable=True)
    livestock_type = db.Column(db.String(50), nullable=False)
    count = db.Column(db.Integer, nullable=False)

    # ── Client-declared figure from the application (NOT binding) ─────────
    estimated_value = db.Column(db.Numeric(15, 2), nullable=False)

    # ── NEW: figures from the valuer's report, captured at approval ───────
    current_market_value = db.Column(db.Numeric(15, 2), nullable=True)
    forced_value         = db.Column(db.Numeric(15, 2), nullable=True)

    valuation_value = db.Column(db.Numeric(15, 2))
    description = db.Column(db.Text, default='Available for purchase')
    location    = db.Column(db.Text, default='Isinya, Kajiado')
    photos      = db.Column(db.JSON)
    status      = db.Column(db.String(20), default='active')
    ownership_type = db.Column(db.String(20), default='company')
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    production_classification = db.Column(db.String(100), nullable=True)

    investor = db.relationship('Investor', backref='livestock', lazy=True)

    # ── THE single source of truth for collateral value everywhere ────────
    @property
    def collateral_value(self):
        """
        The binding collateral value used throughout the system.

        • New loans approved after the two-value rollout: returns `forced_value`.
        • Legacy loans (forced_value is NULL): falls back to `estimated_value`,
          preserving the old behaviour unchanged.
        """
        if self.forced_value is not None:
            return self.forced_value
        return self.estimated_value

    @property
    def collateral_value_float(self):
        v = self.collateral_value
        return float(v) if v is not None else 0.0

    def to_dict(self):
        return {
            'id': self.id,
            'client_id': self.client_id,
            'investor_id': self.investor_id,
            'livestock_type': self.livestock_type,
            'count': self.count,

            # Old field kept for backward-compat / client input
            'estimated_value': float(self.estimated_value or 0),

            # NEW fields
            'current_market_value': float(self.current_market_value) if self.current_market_value is not None else None,
            'forced_value':         float(self.forced_value)         if self.forced_value         is not None else None,

            # Convenience — what the rest of the UI should display as "collateral value"
            'collateral_value': self.collateral_value_float,

            'description': self.description,
            'location':    self.location,
            'photos':      self.photos,
            'status':      self.status,
            'ownership_type': self.ownership_type,
            'investor_name': self.investor.name if self.investor else None,
            'created_at': self.created_at.isoformat(),
            'production_classification': self.production_classification,
        }
    
class Loan(db.Model):
    __tablename__ = 'loans'
    
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=False)
    livestock_id = db.Column(db.Integer, db.ForeignKey('livestock.id'))
    principal_amount = db.Column(db.Numeric(15, 2), nullable=False)
    interest_rate = db.Column(db.Numeric(5, 2), default=30.0)
    total_amount = db.Column(db.Numeric(15, 2), nullable=False)
    amount_paid = db.Column(db.Numeric(15, 2), default=0)
    balance = db.Column(db.Numeric(15, 2), nullable=False)
    # NEW: Track total accrued interest over life of loan (simple, no compounding)
    accrued_interest = db.Column(db.Numeric(15, 2), default=0, nullable=False)

    # NEW: Track funding source
    funding_source = db.Column(db.String(20), default='company')  # 'company' or 'investor'
    investor_id = db.Column(db.Integer, db.ForeignKey('investors.id'), nullable=True)
    
    # NEW: Track principal and interest separately
    principal_paid = db.Column(db.Numeric(15, 2), default=0)
    interest_paid = db.Column(db.Numeric(15, 2), default=0)
    current_principal = db.Column(db.Numeric(15, 2), nullable=False)  # Remaining principal
    # NEW FIELD: Track interest paid in current 7-day period
    disbursement_date = db.Column(db.DateTime)
    due_date = db.Column(db.DateTime, nullable=False)
    last_interest_payment_date = db.Column(db.DateTime)  # NEW: Track when last interest was paid
    status = db.Column(db.String(20), default='pending') # pending, active, completed, rejected, claimed, renewed , waived
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow) 

    interest_type = db.Column(db.String(20), default='compound')  # 'simple' or 'compound'
    collateral_text = db.Column(db.Text)  # manually entered collateral description

    # NEW: Repayment Plan (weekly or daily)
    repayment_plan = db.Column(db.String(20), default='weekly')  # 'weekly' or 'daily'

    # Next of Kin details submitted with this specific loan application
    next_of_kin_name = db.Column(db.String(120), nullable=True)
    next_of_kin_id = db.Column(db.String(20), nullable=True)
    next_of_kin_relationship = db.Column(db.String(50), nullable=True)
    next_of_kin_phone = db.Column(db.String(20), nullable=True)

    #for tracking for the sake of defaulted waived loan to revert to original plans
    original_repayment_plan = db.Column(db.String(20), nullable=True)
    original_interest_rate = db.Column(db.Numeric(5, 2), nullable=True)

    # AddED TO ALLOW PRE PROCESSING INTEREST BEFORE DUE DTE
    interest_prepaid_period = db.Column(db.String(20), nullable=True)
    interest_prepaid_amount = db.Column(db.Numeric(15, 2), default=Decimal('0'))

    # loan hierarchy (for renewals and waivers)
    parent_loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=True)
    root_loan_id   = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=True, index=True)

    # last date when an accrual was recorded (to avoid duplicate ledger entries)
    last_accrual_recorded = db.Column(db.DateTime, nullable=True)

    last_compounding_date = db.Column(db.DateTime, nullable=True)


    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # approval audit
    approved_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)



    # relationships
    investor = db.relationship('Investor', backref='loans', lazy=True)   
    livestock = db.relationship('Livestock', backref='loan', lazy='joined')
    payments = db.relationship('Payment', backref='loan', lazy='dynamic', cascade='all, delete-orphan')
    comments = db.relationship('Comment', back_populates='loan', lazy='dynamic', cascade='all, delete-orphan')
    approver = db.relationship('User', foreign_keys=[approved_by])

    
    def to_dict(self):
        return {
            'id': self.id,
            'client_id': self.client_id,
            'client_name': self.client.full_name if self.client else None,
            'livestock_id': self.livestock_id,
            'principal_amount': float(self.principal_amount),
            'interest_rate': float(self.interest_rate),
            'total_amount': float(self.total_amount),
            'amount_paid': float(self.amount_paid),
            'balance': float(self.balance),
            'accrued_interest': float(self.accrued_interest),
            'funding_source': self.funding_source,
            'investor_id': self.investor_id,
            'investor_name': self.investor.name if self.investor else None,
            'principal_paid': float(self.principal_paid),
            'interest_paid': float(self.interest_paid),
            'current_principal': float(self.current_principal),
            'disbursement_date': self.disbursement_date.isoformat() if self.disbursement_date else None,
            'due_date': self.due_date.isoformat() if self.due_date else None,
            'last_interest_payment_date': self.last_interest_payment_date.isoformat() if self.last_interest_payment_date else None,
            'status': self.status,
            'notes': self.notes,
            'created_at': self.created_at.isoformat(),
            'interest_type': self.interest_type,
            'collateral_text': self.collateral_text,
            'repayment_plan': self.repayment_plan,
            'next_of_kin_name': self.next_of_kin_name,
            'next_of_kin_id': self.next_of_kin_id,
            'next_of_kin_relationship': self.next_of_kin_relationship,
            'next_of_kin_phone': self.next_of_kin_phone,
            'interest_prepaid_period': self.interest_prepaid_period,# Added
            'interest_prepaid_amount': float(self.interest_prepaid_amount or 0),# Added
            'parent_loan_id': self.parent_loan_id,
            'root_loan_id': self.root_loan_id,
            'last_compounding_date': self.last_compounding_date.isoformat() if self.last_compounding_date else None,
            'approved_by': self.approved_by,
            'approved_by_name': self.approver.username if self.approver else None,
            'approved_at': self.approved_at.isoformat() if self.approved_at else None,
        }

class LoanLedger(db.Model):
    __tablename__ = 'loan_ledger'

    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False, index=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transactions.id'), nullable=True)

    # ── NEW: chain key that survives renewals / waivers ──
    root_loan_id = db.Column(
        db.Integer,
        db.ForeignKey('loans.id'),
        nullable=True,
        index=True,
    )

    event_type = db.Column(db.String(50), nullable=False)
    event_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)

    # ── NEW: deterministic ordering for multiple events on the same date ──
    sequence = db.Column(
        db.BigInteger,
        nullable=False,
        default=0,
        server_default='0',
        index=True,
    )

    principal_balance = db.Column(db.Numeric(15, 2), nullable=False, default=0)
    interest_balance = db.Column(db.Numeric(15, 2), nullable=False, default=0)
    penalty_balance = db.Column(db.Numeric(15, 2), nullable=False, default=0)
    total_outstanding = db.Column(db.Numeric(15, 2), nullable=False, default=0)
    amount = db.Column(db.Numeric(15, 2), nullable=False, default=0)

    # ── NEW: persisted period label, e.g. "Day 4" or "Wk 2 (18 Sep–24 Sep)" ──
    period_label = db.Column(db.String(32), nullable=True)

    notes = db.Column(db.Text, nullable=True)
    reference = db.Column(db.String(100), nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # relationships — explicit foreign_keys because loan_id AND root_loan_id
    # both point at loans.id
    loan = db.relationship(
        'Loan',
        foreign_keys=[loan_id],
        backref=db.backref('ledger_entries', lazy='dynamic'),
    )
    root_loan = db.relationship('Loan', foreign_keys=[root_loan_id])
    transaction = db.relationship('Transaction', backref='ledger_entry')

class Transaction(db.Model):
    __tablename__ = 'transactions'
    
    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=True)  # Made nullable for non-loan transactions
    investor_id = db.Column(db.Integer, db.ForeignKey('investors.id'), nullable=True)  # NEW: For investor transactions
    transaction_type = db.Column(db.String(20), nullable=False)  # disbursement, payment, topup, adjustment, investor_topup, investor_adjustment, investor_return
    payment_type = db.Column(db.String(20))  # principal, interest, investment, return
    amount = db.Column(db.Numeric(15, 2), nullable=False)
    payment_method = db.Column(db.String(20))
    mpesa_receipt = db.Column(db.String(50))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    status = db.Column(db.String(20), default='completed')
    mpesa_reference = db.Column(db.String(50))
    merchant_request_id = db.Column(db.String(50))
    checkout_request_id = db.Column(db.String(50))
    phone_number = db.Column(db.String(20))
    reference = db.Column(db.String(100), nullable=True)
    
    # Relationships
    loan = db.relationship('Loan', backref=db.backref('transactions', lazy=True))
    investor = db.relationship('Investor', backref=db.backref('transactions', lazy=True))  # NEW
    
    def to_dict(self):
        created_at_iso = self.created_at.isoformat() if self.created_at else datetime.utcnow().isoformat()
        
        return {
            'id': self.id,
            'loan_id': self.loan_id,
            'investor_id': self.investor_id,
            'transaction_type': self.transaction_type,
            'payment_type': self.payment_type,
            'amount': float(self.amount),
            'payment_method': self.payment_method,
            'mpesa_receipt': self.mpesa_receipt,
            'notes': self.notes,
            'created_at': created_at_iso,
            'created_by': self.created_by,
            'status': self.status,
            'mpesa_reference': self.mpesa_reference,
            'merchant_request_id': self.merchant_request_id,
            'checkout_request_id': self.checkout_request_id,
            'phone_number': self.phone_number,
            'date': created_at_iso,
            'investor_name': self.investor.name if self.investor else None,
            'reference': self.reference,
        }

class Payment(db.Model):
    __tablename__ = 'payments'
    
    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False)
    phone_number = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Numeric(15, 2), nullable=False)
    payment_type = db.Column(db.String(20))  # NEW: principal or interest
    merchant_request_id = db.Column(db.String(100))
    checkout_request_id = db.Column(db.String(100), unique=True, index=True)
    mpesa_receipt_number = db.Column(db.String(50))
    transaction_date = db.Column(db.DateTime)
    status = db.Column(db.String(20), default='pending')
    result_code = db.Column(db.String(10))
    result_desc = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'loan_id': self.loan_id,
            'phone_number': self.phone_number,
            'amount': float(self.amount),
            'payment_type': self.payment_type,
            'merchant_request_id': self.merchant_request_id,
            'checkout_request_id': self.checkout_request_id,
            'mpesa_receipt_number': self.mpesa_receipt_number,
            'transaction_date': self.transaction_date.isoformat() if self.transaction_date else None,
            'status': self.status,
            'result_desc': self.result_desc,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat()
        }

class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    action = db.Column(db.String(100), nullable=False)
    entity_type = db.Column(db.String(50))
    entity_id = db.Column(db.Integer)
    details = db.Column(db.JSON)
    ip_address = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'action': self.action,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'details': self.details,
            'ip_address': self.ip_address,
            'created_at': self.created_at.isoformat()
        }  

class Investor(db.Model):
    __tablename__ = 'investors'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False, unique=True, index=True)
    email = db.Column(db.String(100), nullable=True)  
    id_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    
    # CHANGED: Store original investment separately
    initial_investment = db.Column(db.Numeric(15, 2), nullable=False)  # NEW: Original amount
    current_investment = db.Column(db.Numeric(15, 2), nullable=False)  # NEW: Current total (initial + topups)
    total_topups = db.Column(db.Numeric(15, 2), default=0)  # NEW: Track total topups
    
    invested_date = db.Column(db.DateTime, default=datetime.utcnow)
    expected_return_date = db.Column(db.DateTime)
    total_returns_received = db.Column(db.Numeric(15, 2), default=0)
    last_return_date = db.Column(db.DateTime)
    next_return_date = db.Column(db.DateTime)
    agreement_document = db.Column(db.Text)
    account_status = db.Column(db.String(20), default='pending')
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    outstanding_returns = db.Column(db.Numeric(15, 2), default=0)  # NEW
    
    # NEW: prepaid credit for future periods
    credit_balance = db.Column(db.Numeric(15, 2), default=0)
    
    user = db.relationship('User', foreign_keys=[user_id], back_populates='investor_profile', overlaps="investor,investor_user")
    investor_user = db.relationship('User', foreign_keys=[user_id], back_populates='investor', overlaps="investor_profile,user")
    returns = db.relationship('InvestorReturn', backref='investor', lazy='dynamic', cascade='all, delete-orphan')
    
    def __init__(self, **kwargs):
        # Extract investment_amount if provided
        investment_amount = kwargs.pop('investment_amount', None)

        # Call parent constructor
        super(Investor, self).__init__(**kwargs)

        # Set default dates if not provided
        if not self.invested_date:
            self.invested_date = datetime.utcnow()
        if not self.next_return_date:
            # FIRST RETURN: After 5 weeks (35 days) from investment
            self.next_return_date = self.invested_date + timedelta(days=35)
        if not self.expected_return_date:
            # FIRST RETURN: After 5 weeks (35 days) from investment
            self.expected_return_date = self.invested_date + timedelta(days=35)

        # Initialize investment tracking - FIXED LOGIC
        if investment_amount is not None:
            # If investment_amount is provided in kwargs
            self.initial_investment = Decimal(str(investment_amount))
            self.current_investment = Decimal(str(investment_amount))
        elif self.initial_investment is None:
            # If initial_investment is not set, set defaults
            self.initial_investment = Decimal('0')
            self.current_investment = Decimal('0')

        # Always ensure these are set
        if self.total_topups is None:
            self.total_topups = Decimal('0')
        if self.outstanding_returns is None:
            self.outstanding_returns = Decimal('0')
        if self.credit_balance is None:
            self.credit_balance = Decimal('0')
    
    def update_outstanding(self):
        """Check if next_return_date has passed and add expected return to outstanding, applying credit first."""
        today = datetime.utcnow().date()
        updated = False
        
        while self.next_return_date and self.next_return_date.date() <= today:
            expected = self.current_investment * Decimal('0.40')
            
            # Apply credit first
            if self.credit_balance >= expected:
                self.credit_balance -= expected
                # No addition to outstanding
            else:
                remaining = expected - self.credit_balance
                self.outstanding_returns += remaining
                self.credit_balance = Decimal('0')
                
            self.next_return_date += timedelta(days=28)
            updated = True
            
        return updated
    
    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'name': self.name,
            'phone': self.phone,
            'email': self.email or 'N/A',
            'id_number': self.id_number,
            'initial_investment': float(self.initial_investment),
            'current_investment': float(self.current_investment),
            'total_topups': float(self.total_topups),
            'investment_amount': float(self.current_investment),  # Keep for backward compatibility
            'invested_date': self.invested_date.isoformat() if self.invested_date else None,
            'expected_return_date': self.expected_return_date.isoformat() if self.expected_return_date else None,
            'total_returns_received': float(self.total_returns_received),
            'outstanding_returns': float(self.outstanding_returns) if self.outstanding_returns is not None else 0.0,
            'last_return_date': self.last_return_date.isoformat() if self.last_return_date else None,
            'next_return_date': self.next_return_date.isoformat() if self.next_return_date else None,
            'agreement_document': self.agreement_document,
            'account_status': self.account_status,
            'notes': self.notes,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
            'credit_balance': float(self.credit_balance) if self.credit_balance is not None else 0.0,
        }

class InvestorReturn(db.Model):
    __tablename__ = 'investor_returns'
    
    id = db.Column(db.Integer, primary_key=True)
    investor_id = db.Column(db.Integer, db.ForeignKey('investors.id'), nullable=False)
    amount = db.Column(db.Numeric(15, 2), nullable=False)  # 40% of investment
    return_date = db.Column(db.DateTime, nullable=False)
    payment_method = db.Column(db.String(20), default='mpesa')  # mpesa, bank, cash
    mpesa_receipt = db.Column(db.String(50))
    notes = db.Column(db.Text)
    status = db.Column(db.String(20), default='completed')  # completed, pending, failed
    is_early_withdrawal = db.Column(db.Boolean, default=False)  # NEW: Track early withdrawals
    early_withdrawal_fee = db.Column(db.Numeric(15, 2), default=0)  # NEW: Fee amount
    transaction_type = db.Column(db.String(50), default='return')  # 'return', 'topup', 'adjustment_up', 'adjustment_down'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'investor_id': self.investor_id,
            'amount': float(self.amount),
            'return_date': self.return_date.isoformat() if self.return_date else None,
            'payment_method': self.payment_method,
            'mpesa_receipt': self.mpesa_receipt,
            'notes': self.notes,
            'status': self.status,
            'is_early_withdrawal': self.is_early_withdrawal,
            'early_withdrawal_fee': float(self.early_withdrawal_fee),
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
    
class PasswordResetToken(db.Model):
    __tablename__ = 'password_reset_tokens'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    token = db.Column(db.String(255), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False)
    
    # Relationship
    user = db.relationship('User', backref=db.backref('reset_tokens', lazy=True))
    
    def is_valid(self):
        """Check if token is valid and not expired"""
        return (not self.used and 
                datetime.utcnow() < self.expires_at)
    
    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'token': self.token,
            'created_at': self.created_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'used': self.used,
            'is_valid': self.is_valid()
        }
    
class CompanyGalleryImage(db.Model):
    __tablename__ = 'company_gallery_images'
    
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(50), nullable=False)      # e.g. 'event', 'operations', 'services', 'team'
    title = db.Column(db.String(200), nullable=False)        # e.g. 'Grand Opening Ceremony'
    description = db.Column(db.Text, nullable=True)          # optional description
    image_url = db.Column(db.String(500), nullable=False)    # Cloudinary URL
    public_id = db.Column(db.String(200), nullable=True)     # Cloudinary public_id (for deletion)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    date_taken = db.Column(db.Date, nullable=True)           # optional custom date, falls back to created_at

    def to_dict(self):
        return {
            'id': self.id,
            'category': self.category,
            'title': self.title,
            'description': self.description or '',
            'src': self.image_url,
            'thumbnail': self.image_url,
            'date': (self.date_taken or self.created_at.date()).isoformat(),
            'created_at': self.created_at.isoformat()
        }
    
class Comment(db.Model):
    __tablename__ = 'comments'
    
    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('comments.id'), nullable=True)
    
    content = db.Column(db.Text, nullable=False)
    edited = db.Column(db.Boolean, default=False)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    loan = db.relationship('Loan', back_populates='comments')
    user = db.relationship('User')
    
    # Self-referential relationship for replies (threaded comments)
    replies = db.relationship(
        'Comment', 
        backref=db.backref('parent', remote_side=[id]),
        cascade='all, delete-orphan',
        lazy='dynamic'
    )

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,           # <-- expose user_id for edit check
            'user': self.user.username,
            'username': self.user.username,
            'role': self.user.role,
            'content': self.content,
            'created_at': self.created_at.isoformat() + 'Z',        # <-- Z suffix = UTC
            'updated_at': (self.updated_at.isoformat() + 'Z') if self.updated_at else None,
            'edited': self.edited,
            'parent_id': self.parent_id,
            'replies': [reply.to_dict() for reply in self.replies.order_by(Comment.created_at)] if self.replies else []
        }

class UserLoanCommentRead(db.Model):
    __tablename__ = 'user_loan_comment_read'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), primary_key=True)
    last_read_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship('User')
    loan = db.relationship('Loan')

class PrivateMessage(db.Model):
    __tablename__ = 'private_messages'
    
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    recipient_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)  # nullable for group messages
    
    content = db.Column(db.Text, nullable=False)
    read = db.Column(db.Boolean, default=False)          # keep for backward compatibility
    
    # NEW status fields for fine‑grained tracking
    status = db.Column(db.String(20), default='sent')    # 'sent', 'delivered', 'read'
    delivered_at = db.Column(db.DateTime, nullable=True)
    read_at = db.Column(db.DateTime, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    edited     = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, nullable=True)

    group_id = db.Column(db.Integer, db.ForeignKey('groups.id'), nullable=True)
    is_system_message = db.Column(db.Boolean, default=False)   # for leave/join messages
    
    # Attachment fields (already present)
    attachment_url = db.Column(db.String(500), nullable=True)
    attachment_type = db.Column(db.String(255), nullable=True)
    attachment_name = db.Column(db.String(255), nullable=True)

    reply_to_id = db.Column(db.Integer, db.ForeignKey('private_messages.id'), nullable=True)
    reply_to = db.relationship('PrivateMessage', remote_side=[id], backref='replies')
    
    # Relationships (unchanged)
    sender = db.relationship('User', foreign_keys=[sender_id], back_populates='sent_messages')
    recipient = db.relationship('User', foreign_keys=[recipient_id], back_populates='received_messages')
    
    def to_dict(self):
        # Flatten reply_to — avoid recursion, keep payload small
        reply_to_data = None
        if self.reply_to:
            reply_to_data = {
                'id':              self.reply_to.id,
                'sender_id':       self.reply_to.sender_id,
                'sender':          self.reply_to.sender.username if self.reply_to.sender else None,
                'content':         self.reply_to.content,
                'attachment_type': self.reply_to.attachment_type,
                'attachment_name': self.reply_to.attachment_name,
                'attachment_url':  self.reply_to.attachment_url,
            }

        return {
            'id':              self.id,
            'sender_id':       self.sender_id,
            'sender':          self.sender.username if self.sender else None,
            'recipient_id':    self.recipient_id,
            'recipient':       self.recipient.username if self.recipient else None,
            'content':         self.content,
            'read':            self.read,
            'status':          self.status,
            'edited':          self.edited,
            'created_at':      (self.created_at.isoformat() + 'Z') if self.created_at else None,
            'updated_at':      (self.updated_at.isoformat() + 'Z') if self.updated_at else None,
            'attachment_url':  self.attachment_url,
            'attachment_type': self.attachment_type,
            'attachment_name': self.attachment_name,
            'is_system_message': self.is_system_message,
            'group_id':        self.group_id,
            'reply_to':        reply_to_data,
        }
    
class MessageAttachment(db.Model):
    __tablename__ = 'message_attachments'
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(100), nullable=False)
    file_data = db.Column(db.LargeBinary, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Defaulter(db.Model):
    __tablename__ = 'defaulters'
    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False, unique=True)
    marked_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    marked_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved = db.Column(db.Boolean, default=False)
    resolved_at = db.Column(db.DateTime)

    loan = db.relationship('Loan')
    marker = db.relationship('User')

class DayAssignment(db.Model):
    __tablename__ = 'day_assignments'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    day_of_week = db.Column(db.Integer, nullable=False)  # 0=Monday ... 6=Sunday
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', backref='day_assignments')

    __table_args__ = (db.UniqueConstraint('user_id', 'day_of_week', name='uq_user_day'),)

class ClientAssignment(db.Model):
    __tablename__ = 'client_assignments'
    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False)
    officer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    assigned_date = db.Column(db.DateTime, default=datetime.utcnow)
    assignment_type = db.Column(db.String(20), default='day_based')  # 'day_based', 'manual'
    assigned_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    override_reason = db.Column(db.String(255), nullable=True)
    is_active = db.Column(db.Boolean, default=True)

    loan = db.relationship('Loan', backref='assignments')
    officer = db.relationship('User', foreign_keys=[officer_id])
    assigner = db.relationship('User', foreign_keys=[assigned_by])

class ReportComment(db.Model):
    __tablename__ = 'report_comments'

    id         = db.Column(db.Integer, primary_key=True)
    loan_id    = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False, index=True)
    officer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    report_date = db.Column(db.Date, nullable=False, index=True)

    # ── editable-in-place fields (never part of the frozen snapshot) ──
    comment         = db.Column(db.Text, default='')             # officer's follow-up notes
    director_remark    = db.Column(db.Text, nullable=True)
    director_remark_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    director_remark_at = db.Column(db.DateTime, nullable=True)

    # ── frozen financial snapshot ──
    current_principal = db.Column(db.Numeric(15, 2), nullable=True)
    unpaid_interest   = db.Column(db.Numeric(15, 2), nullable=True)
    total_balance     = db.Column(db.Numeric(15, 2), nullable=True)
    interest_rate     = db.Column(db.Numeric(5, 2),  nullable=True)
    repayment_plan    = db.Column(db.String(20),     nullable=True)
    client_name       = db.Column(db.String(120),    nullable=True)
    phone             = db.Column(db.String(20),     nullable=True)

    # ── freeze flag ──
    # Once True, the financial columns and report_date + loan_id + officer_id
    # MUST NOT change. Only `comment` and `director_remark*` may be updated.
    finalized   = db.Column(db.Boolean, default=False, server_default=db.text('false'), nullable=False, index=True)
    finalized_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('loan_id', 'officer_id', 'report_date',
                            name='uq_report_comment_identity'),
    )

    loan = db.relationship('Loan', backref='report_comments')
    officer = db.relationship('User', foreign_keys=[officer_id], backref='report_comments')
    director_remarker = db.relationship('User', foreign_keys=[director_remark_by])

class ReportApproval(db.Model):
    """
    One row per (officer_id, report_date).
    Tracks the director's approval status of the day's report for that
    officer, plus the report-level general remarks.

    status: 'pending' | 'approved'
    """
    __tablename__ = 'report_approvals'

    id = db.Column(db.Integer, primary_key=True)
    officer_id  = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    report_date = db.Column(db.Date, nullable=False, index=True)

    general_remarks = db.Column(db.Text, nullable=True)

    status      = db.Column(db.String(20), nullable=False, default='pending')
    approved_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('officer_id', 'report_date', name='uq_report_approval'),
    )

    # ─── Relationships ───
    # Again, two FKs to users.id → explicit foreign_keys required.
    officer  = db.relationship('User', foreign_keys=[officer_id])
    approver = db.relationship('User', foreign_keys=[approved_by])

class FlaggedLoan(db.Model):
    __tablename__ = 'flagged_loans'
    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False)
    flagged_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    flagged_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved = db.Column(db.Boolean, default=False)
    resolved_at = db.Column(db.DateTime, nullable=True)
    resolved_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    previous_officer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    valuer_notes = db.Column(db.Text, nullable=True)
    flag_reason = db.Column(db.String(255), nullable=True)

    # ── Director's remark on the valuer's recovery notes ──
    director_remark    = db.Column(db.Text, nullable=True)
    director_remark_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    director_remark_at = db.Column(db.DateTime, nullable=True)

    loan = db.relationship('Loan', backref='flag_entry')
    flagger = db.relationship('User', foreign_keys=[flagged_by])
    resolver = db.relationship('User', foreign_keys=[resolved_by])
    previous_officer = db.relationship('User', foreign_keys=[previous_officer_id])
    director_remarker = db.relationship('User', foreign_keys=[director_remark_by])

# ================== Dynamic Roles & Permissions ==================

class Role(db.Model):
    __tablename__ = 'roles'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)   # e.g. 'hr_manager'
    description = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    users = db.relationship('User', back_populates='role_obj', lazy='dynamic')
    menu_items = db.relationship('RoleMenuItem', back_populates='role', lazy='joined', cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'menu_items': [rim.menu_item.key for rim in self.menu_items]
        }

class MenuItem(db.Model):
    __tablename__ = 'menu_items'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(50), unique=True, nullable=False)    # e.g. 'overview', 'investors'
    label = db.Column(db.String(100), nullable=False)
    icon = db.Column(db.String(50), nullable=False)                # FontAwesome class
    path = db.Column(db.String(100), nullable=False)               # frontend route
    parent_id = db.Column(db.Integer, db.ForeignKey('menu_items.id'), nullable=True)
    order = db.Column(db.Integer, default=0)

    parent = db.relationship('MenuItem', remote_side=[id], backref='children')
    role_assignments = db.relationship('RoleMenuItem', back_populates='menu_item', cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'key': self.key,
            'label': self.label,
            'icon': self.icon,
            'path': self.path,
            'parent_id': self.parent_id,
            'order': self.order
        }

class RoleMenuItem(db.Model):
    __tablename__ = 'role_menu_items'
    id = db.Column(db.Integer, primary_key=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=False)
    menu_item_id = db.Column(db.Integer, db.ForeignKey('menu_items.id'), nullable=False)

    role = db.relationship('Role', back_populates='menu_items')
    menu_item = db.relationship('MenuItem', back_populates='role_assignments')

# ========== SALARY ADVANCE & MANAGEMENT ==========

class StaffSalarySetting(db.Model):
    __tablename__ = 'staff_salary_settings'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    month = db.Column(db.String(7), nullable=False)          # 'YYYY-MM'
    salary_amount = db.Column(db.Numeric(15, 2), nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('user_id', 'month', name='uq_staff_salary_month'),)
    user = db.relationship('User', backref='salary_settings')

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'month': self.month,
            'salary_amount': float(self.salary_amount),
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat()
        }

class SalaryAdvanceRequest(db.Model):
    __tablename__ = 'salary_advance_requests'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    amount = db.Column(db.Numeric(15, 2), nullable=False)
    note = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default='pending')     # pending, approved, rejected, paid
    requested_at = db.Column(db.DateTime, default=datetime.utcnow)
    processed_at = db.Column(db.DateTime, nullable=True)
    rejected_reason = db.Column(db.Text, nullable=True)
    mpesa_reference = db.Column(db.String(50), nullable=True)
    payment_method = db.Column(db.String(20), nullable=True)  # mpesa, cash
    month = db.Column(db.String(7), nullable=False)
    user = db.relationship('User', backref='advance_requests')

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'username': self.user.username if self.user else None,
            'amount': float(self.amount),
            'note': self.note,
            'status': self.status,
            'requested_at': self.requested_at.isoformat() if self.requested_at else None,
            'processed_at': self.processed_at.isoformat() if self.processed_at else None,
            'rejected_reason': self.rejected_reason,
            'mpesa_reference': self.mpesa_reference,
            'payment_method': self.payment_method,
            'month': self.month,
        }

class SalaryTransaction(db.Model):
    __tablename__ = 'salary_transactions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    month = db.Column(db.String(7), nullable=False)
    amount = db.Column(db.Numeric(15, 2), nullable=False)
    transaction_type = db.Column(db.String(20), nullable=False)  # 'advance', 'salary_payment'
    reference = db.Column(db.String(50), nullable=True)
    payment_method = db.Column(db.String(20), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    advance_request_id = db.Column(db.Integer, db.ForeignKey('salary_advance_requests.id'), nullable=True)

    user = db.relationship('User', foreign_keys=[user_id])
    creator = db.relationship('User', foreign_keys=[created_by])
    advance_request = db.relationship('SalaryAdvanceRequest', backref='transaction')

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'username': self.user.username if self.user else None,
            'month': self.month,
            'amount': float(self.amount),
            'transaction_type': self.transaction_type,
            'reference': self.reference,
            'payment_method': self.payment_method,
            'notes': self.notes,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'created_by': self.created_by,
        }

class CallLog(db.Model):
    __tablename__ = 'call_logs'
    id = db.Column(db.Integer, primary_key=True)
    call_type = db.Column(db.String(10), nullable=False)   # 'voice' or 'video'
    status = db.Column(db.String(20), default='missed')    # 'missed', 'answered', 'declined', 'ended'
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    ended_at = db.Column(db.DateTime, nullable=True)
    duration_seconds = db.Column(db.Integer, default=0)

    # For 1‑on‑1 calls
    caller_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    callee_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    # For group calls
    is_group = db.Column(db.Boolean, default=False)
    group_participants = db.Column(db.JSON, nullable=True)   # list of user IDs

    # Optional reference to a chat message (to show call history)
    message_id = db.Column(db.Integer, db.ForeignKey('private_messages.id'), nullable=True)

    caller = db.relationship('User', foreign_keys=[caller_id])
    callee = db.relationship('User', foreign_keys=[callee_id])

    def to_dict(self):
        return {
            'id': self.id,
            'call_type': self.call_type,
            'status': self.status,
            'started_at': self.started_at.isoformat() + 'Z' if self.started_at else None,
            'ended_at': self.ended_at.isoformat() + 'Z' if self.ended_at else None,
            'duration_seconds': self.duration_seconds,
            'caller_id': self.caller_id,
            'callee_id': self.callee_id,
            'is_group': self.is_group,
            'participants': self.group_participants,
            'message_id': self.message_id,
        }
    
class PettyCashFunding(db.Model):
    __tablename__ = 'petty_cash_fundings'
    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.Numeric(15, 2), nullable=False)
    funded_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    funded_at = db.Column(db.DateTime, default=datetime.utcnow)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    funder = db.relationship('User', foreign_keys=[funded_by])

    def to_dict(self):
        return {
            'id': self.id,
            'amount': float(self.amount),
            'funded_by': self.funded_by,
            'funded_by_name': self.funder.username if self.funder else None,
            'funded_at': self.funded_at.isoformat(),
            'notes': self.notes,
            'type': 'funding'
        }

class PettyCashExpense(db.Model):
    __tablename__ = 'petty_cash_expenses'
    id = db.Column(db.Integer, primary_key=True)
    description = db.Column(db.String(255), nullable=False)
    amount = db.Column(db.Numeric(15, 2), nullable=False)
    date = db.Column(db.Date, nullable=False, default=datetime.utcnow().date)
    recorded_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    notes = db.Column(db.Text)
    attachments = db.Column(db.JSON, default=[])  # list of Cloudinary URLs or file paths
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    recorder = db.relationship('User', foreign_keys=[recorded_by])

    def to_dict(self):
        return {
            'id': self.id,
            'description': self.description,
            'amount': float(self.amount),
            'date': self.date.isoformat(),
            'recorded_by': self.recorded_by,
            'recorded_by_name': self.recorder.username if self.recorder else None,
            'notes': self.notes,
            'attachments': self.attachments or [],
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
            'type': 'expense'
        }

class CompanyDocument(db.Model):
    __tablename__ = 'company_documents'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)          # user‑given name
    category = db.Column(db.String(50), nullable=False)       # e.g. 'policy', 'financial', 'certificate'
    file_url = db.Column(db.String(500), nullable=False)      # Cloudinary URL or DB attachment URL
    file_type = db.Column(db.String(50))                      # 'image' or 'file'
    public_id = db.Column(db.String(200), nullable=True)      # for Cloudinary deletion
    attachment_id = db.Column(db.Integer, db.ForeignKey('message_attachments.id'), nullable=True)  # for DB‑stored files
    uploaded_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    uploader = db.relationship('User', foreign_keys=[uploaded_by])
    attachment = db.relationship('MessageAttachment', foreign_keys=[attachment_id])

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'category': self.category,
            'file_url': self.file_url,
            'file_type': self.file_type,
            'description': self.description,
            'uploaded_by': self.uploaded_by,
            'uploaded_by_name': self.uploader.username if self.uploader else None,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
        }
    
# -------------------------------------------------------------------
# GROUP CHAT MODELS
# -------------------------------------------------------------------

class Group(db.Model):
    __tablename__ = 'groups'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)          # supports emojis
    profile_picture = db.Column(db.Text, nullable=True)       # base64 or URL
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    members = db.relationship('GroupMember', back_populates='group', cascade='all, delete-orphan')
    messages = db.relationship('PrivateMessage', backref='group', lazy='dynamic')

    creator = db.relationship('User', foreign_keys=[created_by])

    def to_dict(self, include_members=False):
        data = {
            'id': self.id,
            'name': self.name,
            'profile_picture': self.profile_picture,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat() + 'Z',
            'member_count': len(self.members)
        }
        if include_members:
            data['members'] = [m.to_dict() for m in self.members]
        return data

class GroupMember(db.Model):
    __tablename__ = 'group_members'

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('groups.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_admin = db.Column(db.Boolean, default=False)          # future use
    is_active = db.Column(db.Boolean, default=True)          # false after leaving
    last_read_at = db.Column(db.DateTime, nullable=True)

    group = db.relationship('Group', back_populates='members')
    user = db.relationship('User')

    __table_args__ = (db.UniqueConstraint('group_id', 'user_id', name='uq_group_member'),)

    def to_dict(self):
        return {
            'user_id': self.user_id,
            'username': self.user.username,
            'joined_at': self.joined_at.isoformat() + 'Z',
            'is_admin': self.is_admin,
            'is_active': self.is_active
        }
    
class GroupReadStatus(db.Model):
    __tablename__ = 'group_read_status'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey('groups.id'), nullable=False)
    last_read_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('user_id', 'group_id', name='uq_group_read'),)

    user = db.relationship('User')
    group = db.relationship('Group')

class FlaggedLoanNote(db.Model):
    """
    Per-user notes on a flagged loan.
    Each valuer / Annie / any other authorised user has their own note
    for the same loan, so their reports never overwrite each other.
    """
    __tablename__ = 'flagged_loan_notes'

    id         = db.Column(db.Integer, primary_key=True)
    loan_id    = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False, index=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    notes      = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('loan_id', 'user_id', name='uq_flagged_loan_user'),
    )

    loan = db.relationship('Loan')
    user = db.relationship('User')

    def to_dict(self):
        return {
            'id':         self.id,
            'loan_id':    self.loan_id,
            'user_id':    self.user_id,
            'username':   self.user.username if self.user else None,
            'notes':      self.notes or '',
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
    
class PromissoryNote(db.Model):
    __tablename__ = 'promissory_notes'

    id             = db.Column(db.Integer, primary_key=True)
    loan_id        = db.Column(db.Integer, db.ForeignKey('loans.id'),
                               nullable=False, index=True)
    issued_by_id   = db.Column(db.Integer, db.ForeignKey('users.id'),
                               nullable=True)
    issued_at      = db.Column(db.DateTime, default=datetime.utcnow,
                               nullable=False, index=True)
    amount_to_pay  = db.Column(db.Numeric(15, 2), default=0)
    total_balance  = db.Column(db.Numeric(15, 2), default=0)
    due_date       = db.Column(db.Date, nullable=True)
    notes          = db.Column(db.Text, nullable=True)

    loan      = db.relationship('Loan',
                  backref=db.backref('promissory_notes',
                                     lazy='dynamic',
                                     cascade='all, delete-orphan'))
    issued_by = db.relationship('User', foreign_keys=[issued_by_id])

    def to_dict(self):
        return {
            'id': self.id,
            'loan_id': self.loan_id,
            'issued_by_id': self.issued_by_id,
            'issued_by_username': self.issued_by.username if self.issued_by else None,
            'issued_at': self.issued_at.isoformat() + 'Z' if self.issued_at else None,
            'amount_to_pay': float(self.amount_to_pay or 0),
            'total_balance': float(self.total_balance or 0),
            'due_date': self.due_date.isoformat() if self.due_date else None,
            'notes': self.notes or '',
        }