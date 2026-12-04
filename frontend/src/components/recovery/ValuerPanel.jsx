// components/recovery/ValuerPanel.jsx
import { useState, useEffect, useCallback, useRef } from 'react';
import { useAuth } from '../../context/AuthContext';
import { recoveryAPI, adminAPI } from '../../services/api';
import { showToast } from '../common/Toast';
import Modal from '../common/Modal';
import ConfirmationDialog from '../common/ConfirmationDialog';
import { generateValuerReportFromData, generateLoanInvoicePDF } from '../admin/ReceiptPDF';
import PaymentModal from './PaymentModal';

/**
 * Which roles may VIEW the flagged-clients panel at all.
 * Keep this list in sync with the backend decorator on
 * `GET /api/recovery/flagged-clients`.
 */
const CAN_VIEW_FLAGGED = (user) => {
  if (!user) return false;
  const role     = (user.role     || '').toLowerCase();
  const username = (user.username || '').toLowerCase();
  return (
    ['valuer', 'admin', 'director', 'hr_manager',
     'client_relations_officer'].includes(role) ||
    username === 'annie'
  );
};

/**
 * ValuerPanel props:
 *  - editable   (default true)  → show the notes textarea, allow saving own notes
 *  - monitorMode(default false) → read ALL valuers' notes for each flagged loan (read-only)
 *  - canResolve (default null)  → show the Resolve button. If null, falls back to
 *                                 role-based permission (valuer / director / Annie). *
 * Typical usage:
 *   <ValuerPanel editable={isValuer} monitorMode={!isValuer} />
 *     valuer:   writes own notes, can resolve
 *     director: reads all valuers' notes, writes the director's remark
 */
const ValuerPanel = ({ editable = true, monitorMode = false }) => {
  const { user, userRole } = useAuth();

  const effectiveRole = (user?.role || userRole || '')
    .toString()
    .toLowerCase()
    .trim();

  const effectiveUsername = (user?.username || '')
    .toString()
    .toLowerCase()
    .trim();

  const canView =
    ['valuer', 'admin', 'director', 'hr_manager', 'client_relations_officer']
      .includes(effectiveRole) ||
    effectiveUsername === 'annie';

  const canResolveFinal =
    ['valuer', 'director'].includes(effectiveRole) ||
    effectiveUsername === 'annie';
 

  const [flaggedClients, setFlaggedClients] = useState([]);
  // Only start in "loading" if we're actually going to fetch
  const [loading, setLoading] = useState(canView);
  const [selectedClient, setSelectedClient] = useState(null);
  const [showCommentsModal, setShowCommentsModal] = useState(false);
  const [reportComments, setReportComments] = useState([]);
  const [loadingComments, setLoadingComments] = useState(false);
  const [branchFilter, setBranchFilter] = useState('all');

  // Director's remark on the valuer's notes — one remark per flagged loan
  const [savingRemark, setSavingRemark] = useState(false);
  const remarkDebounceRef = useRef(null);

  // Monitor-mode data: { "<loan_id>": [ { user_id, username, notes, updated_at }, ... ] }
  const [allValuerNotes, setAllValuerNotes] = useState({});
  const [loadingAllNotes, setLoadingAllNotes] = useState(false);

  const [showResolveModal, setShowResolveModal] = useState(false);
  const [resolveLoanId, setResolveLoanId] = useState(null);

  const [showLoanDetailsModal, setShowLoanDetailsModal] = useState(false);
  const [selectedLoanDetails, setSelectedLoanDetails] = useState(null);

  const [showImageModal, setShowImageModal] = useState(false);
  const [selectedImage, setSelectedImage] = useState(null);

  // Payment modal
  const [showPaymentModal, setShowPaymentModal] = useState(false);
  const [selectedLoanForPayment, setSelectedLoanForPayment] = useState(null);

  const noteTimeout = useRef({});

  // ─────────────────────────────── Helpers ───────────────────────────────
  const formatCurrency = (amount) =>
    new Intl.NumberFormat('en-KE', {
      style: 'currency',
      currency: 'KES',
      minimumFractionDigits: 0,
    }).format(amount || 0);

  const formatDate = (dateStr) => {
    if (!dateStr) return 'N/A';
    try {
      return new Date(dateStr).toLocaleDateString('en-GB');
    } catch {
      return 'N/A';
    }
  };

  // ────────────────────────────── Data loading ───────────────────────────
  // Fetch flagged clients (SKIPPED ENTIRELY for users who can't view them)
  const fetchFlagged = useCallback(async () => {
    if (!canView) return;                    // ← hard stop, no request
    try {
      const res = await recoveryAPI.getFlaggedClients();
      setFlaggedClients(res.data || []);
    } catch (err) {
      const status = err.response?.status;
      // 401/403 = permission issue, already handled by the outer guard.
      // Do NOT spam the user with a toast they can't act on.
      if (status !== 401 && status !== 403) {
        showToast.error('Failed to load flagged clients');
      }
      setFlaggedClients([]);
    } finally {
      setLoading(false);
    }
  }, [canView]);

  useEffect(() => {
    fetchFlagged();
  }, [fetchFlagged]);

  // Monitor mode → fetch every valuer's notes for every flagged loan
  useEffect(() => {
    if (!canView) return;                    // ← same guard here
    if (!monitorMode) return;
    const run = async () => {
      setLoadingAllNotes(true);
      try {
        const res = await recoveryAPI.getAllValuerNotes();
        setAllValuerNotes(res.data || {});
      } catch (err) {
        const status = err.response?.status;
        if (status !== 401 && status !== 403) {
          console.error('Failed to load all valuer notes', err);
          showToast.error('Failed to load valuer notes');
        }
        setAllValuerNotes({});
      } finally {
        setLoadingAllNotes(false);
      }
    };
    run();
  }, [monitorMode, canView]);

  // Auto-set branch filter based on logged-in valuer's default_branch
  useEffect(() => {
    if (user && user.role === 'valuer' && user.default_branch) {
      setBranchFilter(user.default_branch);
    }
  }, [user]);

  // Fetch the officer's daily report comments for a loan (read-only context)
  const fetchReportComments = async (loanId) => {
    setLoadingComments(true);
    try {
      const res = await recoveryAPI.getLoanReportComments(loanId);
      setReportComments(res.data || []);
    } catch (err) {
      console.error('Failed to load report comments', err);
      setReportComments([]);
    } finally {
      setLoadingComments(false);
    }
  };

  // Auto-save valuer notes (only when editable)
  const autoSaveNotes = (loanId, value) => {
    if (!editable) return;
    if (noteTimeout.current[loanId]) clearTimeout(noteTimeout.current[loanId]);
    noteTimeout.current[loanId] = setTimeout(async () => {
      try {
        await recoveryAPI.updateValuerNotes(loanId, value);
        setFlaggedClients(prev =>
          prev.map(c =>
            c.loan_id === loanId ? { ...c, valuer_notes: value } : c
          )
        );
      } catch (err) {
        console.error('Auto-save failed', err);
      }
    }, 600);
  };

  // Director's remark on the valuer's notes — debounced auto-save.
  // An empty value clears the remark on the server.
  const handleDirectorRemarkChange = (value) => {
    const loanId = selectedClient.loan_id;

    // Optimistic update: the modal copy AND the table list copy,
    // so the PDF report sees the latest text too.
    setSelectedClient(prev => ({ ...prev, director_remark: value }));
    setFlaggedClients(prev =>
      prev.map(c => (c.loan_id === loanId ? { ...c, director_remark: value } : c))
    );

    if (remarkDebounceRef.current) clearTimeout(remarkDebounceRef.current);
    setSavingRemark(true);

    remarkDebounceRef.current = setTimeout(async () => {
      try {
        const res = await recoveryAPI.setFlagDirectorRemark(loanId, value);
        const meta = {
          director_remark_at: res.data.director_remark_at,
          director_remark_by: res.data.director_remark_by,
        };
        setSelectedClient(prev =>
          prev?.loan_id === loanId ? { ...prev, ...meta } : prev
        );
        setFlaggedClients(prev =>
          prev.map(c => (c.loan_id === loanId ? { ...c, ...meta } : c))
        );
      } catch (err) {
        showToast.error(
          err.response?.data?.error || 'Failed to save director remark'
        );
      } finally {
        setSavingRemark(false);
      }
    }, 700);
  };

  // ─────────────────────────────── Resolve ───────────────────────────────
  const handleResolveClick = (loanId) => {
    if (!canResolveFinal) return;
    setResolveLoanId(loanId);
    setShowResolveModal(true);
  };

  const confirmResolve = async () => {
    if (!resolveLoanId) return;
    if (!canResolveFinal) {
      showToast.error('You do not have permission to resolve flagged clients');
      setShowResolveModal(false);
      setResolveLoanId(null);
      return;
    }

    try {
      await recoveryAPI.resolveFlag(resolveLoanId);
      showToast.success('Flag resolved, client returned to officer');
      fetchFlagged();
    } catch (err) {
      showToast.error(err.response?.data?.error || 'Failed to resolve');
    } finally {
      setShowResolveModal(false);
      setResolveLoanId(null);
    }
  };

  // ───────────────────────────── Report generation ───────────────────────
  const generateReport = async (download = true) => {
    const reportDate = new Date().toLocaleDateString('en-GB');

    // In monitor mode, merge every valuer's notes into one string per client.
    // `director_remark` already travels with each client object.
    const clientsForReport = monitorMode
      ? filteredClients.map(c => {
          const entries = (allValuerNotes[c.loan_id] || [])
            .filter(e => e.notes && e.notes.trim());
          const combined = entries
            .map(e => `${e.username}: ${e.notes}`)
            .join('  |  ');
          return { ...c, valuer_notes: combined };
        })
      : filteredClients;

    // In monitor mode, the PDF's "Prepared by" line reads Ann Ndura (Monitoring)
    const identityForReport = monitorMode ? 'Ann Ndura (Monitoring)' : user;

    await generateValuerReportFromData(
      clientsForReport,
      reportDate,
      identityForReport,
      download
    );
  };

  // ─────────────────────────────── Invoices ──────────────────────────────
  const handleDownloadInvoice = async (client) => {
    try {
      const loanResponse = await adminAPI.getLoan(client.loan_id);
      const freshLoan = loanResponse.data;
      const txnResponse = await recoveryAPI.getLoanTransactions(client.loan_id);
      await generateLoanInvoicePDF(freshLoan, txnResponse.data || []);
      showToast.success('Invoice downloaded');
    } catch (error) {
      console.error('Invoice error:', error);
      showToast.error('Failed to generate invoice');
    }
  };

  const handleProcessPayment = async (client) => {
    try {
      const loanResponse = await adminAPI.getLoan(client.loan_id);
      const fresh = loanResponse.data;

      // admin.get_loan returns the RAW accrued_interest, which is always 0
      // for weekly loans (interest compounds into principal, it never sits
      // in accrued_interest). The PaymentModal — like the recovery module's
      // own data source — expects accrued_interest to hold the *unpaid*
      // interest for the current period. Alias it here.
      const isWeekly = fresh.repayment_plan === 'weekly';
      const currentPeriodInterest = Number(fresh.current_period_interest ?? 0);
      const periodPrepaid         = Number(fresh.period_interest_prepaid ?? 0);
      const periodFullyPaid       = fresh.period_interest_fully_paid === true;

      const unpaidInterest = isWeekly
        ? (periodFullyPaid ? 0 : Math.max(0, currentPeriodInterest - periodPrepaid))
        : Number(fresh.accrued_interest ?? 0);

      setSelectedLoanForPayment({
        ...fresh,
        accrued_interest: unpaidInterest,   // ← what the modal reads
      });
      setShowPaymentModal(true);
    } catch (err) {
      showToast.error('Failed to load loan details for payment');
    }
  };

  // ──────────────────────────── Branch filtering ─────────────────────────
  const filterByBranch = (clients) => {
    if (branchFilter === 'all') return clients;
    return clients.filter(client => {
      const loc = (client.location || '').toLowerCase();
      if (branchFilter === 'emarti') {
        return loc.includes('emarti');
      }
      return !loc.includes('emarti');
    });
  };

  const filteredClients = filterByBranch(flaggedClients);

  const canProcessPayment =
    ['director', 'valuer'].includes(effectiveRole) ||
    effectiveUsername === 'annie';

  // Who can write the director's remark on the valuer's notes?
  // Matches the backend decorator on PUT /recovery/loan/<id>/director-remark
  const canEditRemark =
    ['director', 'admin', 'hr_manager'].includes(effectiveRole) ||
    effectiveUsername === 'annie';

  // ────────────────────────── Access-restricted view ─────────────────────
  if (!canView) {
    return (
      <div className="card shadow-sm">
        <div className="card-body text-center py-5">
          <i className="fas fa-lock fa-3x text-muted mb-3"></i>
          <h5 className="text-muted">Access restricted</h5>
          <p className="text-muted mb-0">
            Recovery reports are visible to Valuers, Directors, HR and Annie only.
          </p>
        </div>
      </div>
    );
  }

  // ─────────────────────────────── Render ────────────────────────────────
  if (loading) {
    return (
      <div className="text-center py-5">
        <div className="spinner-border text-primary" role="status">
          <span className="visually-hidden">Loading...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="valuers-panel">
      <div className="d-flex justify-content-between align-items-center mb-4 flex-wrap gap-2">
        <h2>📋 Flagged Clients for Recovery</h2>
        <div className="d-flex gap-2">
          <button className="btn btn-info" onClick={() => generateReport(false)}>
            <i className="fas fa-eye me-2"></i>Preview Report
          </button>
          <button className="btn btn-success" onClick={() => generateReport(true)}>
            <i className="fas fa-download me-2"></i>Download Report
          </button>
        </div>
      </div>

      {/* Branch filter buttons */}
      <div className="d-flex flex-wrap gap-3 mb-4">
        <button
          className={`btn ${branchFilter === 'all' ? 'btn-primary' : 'btn-outline-secondary'}`}
          onClick={() => setBranchFilter('all')}
        >
          <i className="fas fa-globe me-1"></i> All
        </button>
        <button
          className={`btn ${branchFilter === 'isinya' ? 'btn-primary' : 'btn-outline-secondary'}`}
          onClick={() => setBranchFilter('isinya')}
        >
          <i className="fas fa-building me-1"></i> Isinya (Kap North Ward)
        </button>
        <button
          className={`btn ${branchFilter === 'emarti' ? 'btn-primary' : 'btn-outline-secondary'}`}
          onClick={() => setBranchFilter('emarti')}
        >
          <i className="fas fa-store me-1"></i> Emarti Branch (Imaroro Ward)
        </button>
      </div>

      <div className="table-responsive">
        <table className="table table-bordered table-hover">
          <thead className="table-light">
            <tr>
              <th>Client Name</th>
              <th>Phone</th>
              <th>Principal (KES)</th>
              <th>Interest (KES)</th>
              <th>Total (KES)</th>
              <th>Collateral Value</th>
              <th>Flagged By</th>
              <th>Location</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {filteredClients.map(client => (
              <tr key={client.loan_id}>
                <td>
                  {client.client_name}
                  <span className={`badge ms-2 ${client.repayment_plan === 'daily' ? 'bg-primary' : 'bg-secondary'}`}>
                    {client.repayment_plan === 'daily' ? 'Daily' : 'Weekly'}
                  </span>
                </td>
                <td>{client.phone}</td>
                <td>{client.current_principal.toLocaleString()}</td>
                <td>{client.unpaid_interest.toLocaleString()}</td>
                <td className="fw-bold text-danger">{client.total_outstanding.toLocaleString()}</td>
                <td>
                  <div className="fw-bold text-primary">
                    {client.collateral_value.toLocaleString()}
                    {client.forced_value != null && (
                      <span className="badge bg-primary ms-1" style={{ fontSize: '0.6rem' }}>
                        FORCED
                      </span>
                    )}
                  </div>
                  {client.current_market_value != null &&
                   client.current_market_value !== client.collateral_value && (
                    <div className="text-muted small">
                      Market: {client.current_market_value.toLocaleString()}
                    </div>
                  )}
                  {client.estimated_value != null &&
                   client.estimated_value !== client.collateral_value &&
                   client.current_market_value == null && (
                    <div className="text-muted small">
                      Client est: {client.estimated_value.toLocaleString()}
                    </div>
                  )}
                </td>
                <td>{client.flagged_by_username}</td>
                <td>{client.location || '—'}</td>
                <td>
                  <div className="btn-group btn-group-sm">
                    <button
                      className="btn btn-sm btn-primary me-1"
                      onClick={async () => {
                        setSelectedClient(client);
                        await fetchReportComments(client.loan_id);
                        setShowCommentsModal(true);
                      }}
                      title="View Comments & Valuer Notes"
                    >
                      <i className="fas fa-comment"></i> Comments
                    </button>
                    <button
                      className="btn btn-sm btn-secondary me-1"
                      onClick={() => {
                        setSelectedLoanDetails(client);
                        setShowLoanDetailsModal(true);
                      }}
                      title="View Full Loan Details"
                    >
                      <i className="fas fa-eye"></i> View Details
                    </button>
                    <button
                      className="btn btn-sm btn-info me-1"
                      onClick={() => handleDownloadInvoice(client)}
                      title="Download Invoice"
                    >
                      <i className="fas fa-file-invoice"></i>
                    </button>

                    {canProcessPayment && (
                      <button
                        className="btn btn-sm btn-success me-1"
                        onClick={() => handleProcessPayment(client)}
                        title="Process Payment"
                      >
                        <i className="fas fa-money-bill-wave"></i> Pay
                      </button>
                    )}

                    {canResolveFinal && (
                      <button
                        className="btn btn-sm btn-warning"
                        onClick={() => handleResolveClick(client.loan_id)}
                        title="Resolve and return to officer"
                      >
                        <i className="fas fa-check"></i> Resolve
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
            {filteredClients.length === 0 && (
              <tr>
                <td colSpan="9" className="text-center text-muted py-4">
                  No flagged clients match the selected branch filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* ─────────────── Comments / Notes Modal ─────────────── */}
      <Modal
        isOpen={showCommentsModal}
        onClose={() => setShowCommentsModal(false)}
        title={`Recovery Comments – ${selectedClient?.client_name}`}
        size="lg"
      >
        {selectedClient && (
          <>
            <div className="mb-3">
              <p><strong>Client:</strong> {selectedClient.client_name}</p>
              <p><strong>Phone:</strong> {selectedClient.phone}</p>
              <p><strong>Loan ID:</strong> {selectedClient.loan_id}</p>
            </div>

            {/* ---------- Notes section ---------- */}
            {monitorMode ? (
              // Director / Annie / admin: read-only stacked view of every valuer's notes
              <div className="mb-3">
                <label className="form-label fw-bold">
                  Valuers' Notes (all authors, read-only)
                </label>
                {loadingAllNotes ? (
                  <div className="text-center py-3">
                    <div className="spinner-border spinner-border-sm"></div>
                  </div>
                ) : (() => {
                  const entries = (allValuerNotes[selectedClient.loan_id] || [])
                    .filter(e => e.notes && e.notes.trim());
                  if (entries.length === 0) {
                    return (
                      <p className="text-muted mb-0">
                        No valuer has written notes for this client yet.
                      </p>
                    );
                  }
                  return (
                    <div className="list-group">
                      {entries.map((e, idx) => (
                        <div key={idx} className="list-group-item">
                          <div className="d-flex justify-content-between">
                            <strong>{e.username}</strong>
                            <small className="text-muted">
                              {e.updated_at
                                ? new Date(e.updated_at).toLocaleString('en-GB', {
                                    day: '2-digit',
                                    month: '2-digit',
                                    year: 'numeric',
                                    hour: '2-digit',
                                    minute: '2-digit',
                                  })
                                : ''}
                            </small>
                          </div>
                          <p
                            className="mt-1 mb-0"
                            style={{ whiteSpace: 'pre-wrap' }}
                          >
                            {e.notes}
                          </p>
                        </div>
                      ))}
                    </div>
                  );
                })()}
              </div>
            ) : (
              <>
                {editable && (
                  <div className="mb-3">
                    <label className="form-label fw-bold">
                      Recovery Officer Notes (auto-saved)
                    </label>
                    <textarea
                      className="form-control"
                      rows="3"
                      value={selectedClient.valuer_notes || ''}
                      onChange={(e) => {
                        const newNotes = e.target.value;
                        setSelectedClient({ ...selectedClient, valuer_notes: newNotes });
                        autoSaveNotes(selectedClient.loan_id, newNotes);
                      }}
                      placeholder="Enter your valuer notes here..."
                    />
                  </div>
                )}

                {!editable && selectedClient.valuer_notes && (
                  <div className="mb-3">
                    <label className="form-label fw-bold">
                      Recovery Officer Notes (read-only)
                    </label>
                    <div className="p-2 bg-light rounded">
                      {selectedClient.valuer_notes}
                    </div>
                  </div>
                )}
              </>
            )}

            {/* ---------- Director's remark on the VALUER'S notes ---------- */}
            {canEditRemark ? (
              <div className="mb-3">
                <label className="form-label fw-bold" style={{ color: '#1e40af' }}>
                  <i className="fas fa-user-tie me-1"></i>
                  Director's Remark on Valuer Notes (auto-saved)
                  {savingRemark && (
                    <span className="spinner-border spinner-border-sm ms-2" />
                  )}
                </label>
                <textarea
                  className="form-control"
                  rows="2"
                  placeholder="Your remark on the valuer's recovery notes above..."
                  value={selectedClient.director_remark || ''}
                  onChange={(e) => handleDirectorRemarkChange(e.target.value)}
                />
                {selectedClient.director_remark_at && (
                  <div className="text-muted mt-1" style={{ fontSize: '0.75rem' }}>
                    <i className="fas fa-clock me-1"></i>
                    Last updated:{' '}
                    {new Date(selectedClient.director_remark_at).toLocaleString('en-GB')}
                  </div>
                )}
              </div>
            ) : selectedClient.director_remark ? (
              <div
                className="alert alert-warning py-2 px-3 mb-3 small"
                style={{ borderLeft: '4px solid #f0ad4e' }}
              >
                <strong>
                  <i className="fas fa-user-tie me-1"></i>
                  Director's Remark
                  {selectedClient.director_remark_by && (
                    <span className="fw-normal ms-1">
                      — {selectedClient.director_remark_by}
                    </span>
                  )}
                </strong>
                <div className="mt-1" style={{ whiteSpace: 'pre-wrap' }}>
                  {selectedClient.director_remark}
                </div>
                {selectedClient.director_remark_at && (
                  <div className="text-muted mt-1" style={{ fontSize: '0.75rem' }}>
                    <i className="fas fa-clock me-1"></i>
                    {new Date(selectedClient.director_remark_at).toLocaleString('en-GB')}
                  </div>
                )}
              </div>
            ) : null}

            <hr />
            <h5>Officer's Daily Report Comments</h5>
            {loadingComments ? (
              <div className="text-center py-3">
                <div className="spinner-border spinner-border-sm"></div>
              </div>
            ) : reportComments.length === 0 ? (
              <p className="text-muted">
                No report comments have been recorded for this client.
              </p>
            ) : (
              <div className="list-group">
                {reportComments.map(comment => (
                  <div key={comment.id} className="list-group-item">
                    {/* ── Header: officer name + when the report was made ── */}
                    <div className="d-flex justify-content-between">
                      <strong>{comment.officer_name}</strong>
                      <small className="text-muted">
                        {comment.report_date && (
                          <>
                            <i className="fas fa-calendar me-1"></i>
                            {comment.report_date}
                            {' • '}
                          </>
                        )}
                        {comment.created_at &&
                          new Date(comment.created_at).toLocaleString('en-GB', {
                            day: '2-digit',
                            month: '2-digit',
                            year: 'numeric',
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                      </small>
                    </div>

                    {/* ── The officer's comment (read-only context) ── */}
                    <p className="mt-1 mb-0" style={{ whiteSpace: 'pre-wrap' }}>
                      {comment.comment}
                    </p>
                  </div>
                ))}
              </div>
            )}

            <div className="mt-3 d-flex justify-content-end">
              <button
                className="btn btn-secondary"
                onClick={() => setShowCommentsModal(false)}
              >
                Close
              </button>
            </div>
          </>
        )}
      </Modal>

      {/* ─────────────── Loan Details Modal ─────────────── */}
      {showLoanDetailsModal && selectedLoanDetails && (
        <Modal
          isOpen={showLoanDetailsModal}
          onClose={() => {
            setShowLoanDetailsModal(false);
            setSelectedLoanDetails(null);
          }}
          title="Loan Details"
          size="lg"
        >
          <div className="row">
            <div className="col-md-6">
              <p><strong>Client Name:</strong> {selectedLoanDetails.client_name}</p>
              <p><strong>Phone:</strong> {selectedLoanDetails.phone}</p>
              <p><strong>ID Number:</strong> {selectedLoanDetails.id_number || 'N/A'}</p>
              <p><strong>Location:</strong> {selectedLoanDetails.location || 'N/A'}</p>
              <p><strong>Disbursement Date:</strong> {formatDate(selectedLoanDetails.disbursement_date)}</p>
              <p><strong>Due Date:</strong> {formatDate(selectedLoanDetails.due_date)}</p>
              <p><strong>Repayment Plan:</strong> {selectedLoanDetails.repayment_plan === 'daily' ? 'Daily (4.5%)' : 'Weekly (30%)'}</p>
              <p><strong>Current Principal:</strong> {formatCurrency(selectedLoanDetails.current_principal)}</p>
              <p><strong>Unpaid Interest:</strong> {formatCurrency(selectedLoanDetails.unpaid_interest)}</p>
              <p><strong>Total Outstanding:</strong> <span className="text-danger fw-bold">{formatCurrency(selectedLoanDetails.total_outstanding)}</span></p>
            </div>
            <div className="col-md-6">
              <p><strong>Livestock Type:</strong> {selectedLoanDetails.livestock_type}</p>
              <p><strong>Count:</strong> {selectedLoanDetails.livestock_count}</p>
              <p><strong>Collateral Value:</strong> {formatCurrency(selectedLoanDetails.collateral_value)}</p>
              <p><strong>Flagged By:</strong> {selectedLoanDetails.flagged_by_username}</p>
              <p><strong>Flagged At:</strong> {formatDate(selectedLoanDetails.flagged_at)}</p>
              <p><strong>Interest Rate:</strong> {selectedLoanDetails.interest_rate}%</p>
            </div>
          </div>

          {selectedLoanDetails.photos && selectedLoanDetails.photos.length > 0 && (
            <div className="mt-3">
              <h6>Livestock Photos</h6>
              <div className="row">
                {selectedLoanDetails.photos.map((photo, index) => (
                  <div key={index} className="col-4 mb-2">
                    <img
                      src={photo}
                      alt={`Livestock ${index + 1}`}
                      className="img-fluid rounded"
                      style={{ height: '150px', width: '100%', objectFit: 'cover', cursor: 'pointer' }}
                      onClick={() => {
                        setSelectedImage(photo);
                        setShowImageModal(true);
                      }}
                    />
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="mt-4 d-flex justify-content-end">
            <button
              className="btn btn-secondary"
              onClick={() => setShowLoanDetailsModal(false)}
            >
              Close
            </button>
          </div>
        </Modal>
      )}

      {/* ─────────────── Image Zoom Modal ─────────────── */}
      {showImageModal && selectedImage && (
        <Modal
          isOpen={showImageModal}
          onClose={() => {
            setShowImageModal(false);
            setSelectedImage(null);
          }}
          title="Livestock Photo"
          size="lg"
        >
          <div className="text-center">
            <img
              src={selectedImage}
              alt="Livestock"
              className="img-fluid rounded"
              style={{ maxHeight: '70vh' }}
            />
          </div>
          <div className="mt-3 text-center">
            <button
              className="btn btn-secondary"
              onClick={() => setShowImageModal(false)}
            >
              Close
            </button>
          </div>
        </Modal>
      )}

      {/* ─────────────── Resolve Confirmation Modal ─────────────── */}
      {canResolveFinal && (
        <ConfirmationDialog
          isOpen={showResolveModal}
          onClose={() => {
            setShowResolveModal(false);
            setResolveLoanId(null);
          }}
          onConfirm={confirmResolve}
          title="Confirm Recovery"
          message="Are you sure you want to add this client back to the recovery module? The client will be returned to the original officer and will no longer appear in your flagged list."
          confirmText="Yes, Add to Recovery Module"
          confirmColor="success"
        />
      )}

      {/* ─────────────── Payment Modal ─────────────── */}
      {showPaymentModal && selectedLoanForPayment && (
        <PaymentModal
          loan={selectedLoanForPayment}
          onClose={() => {
            setShowPaymentModal(false);
            setSelectedLoanForPayment(null);
          }}
          onSuccess={() => {
            fetchFlagged();
            setShowPaymentModal(false);
            setSelectedLoanForPayment(null);
          }}
        />
      )}
    </div>
  );
};

export default ValuerPanel;