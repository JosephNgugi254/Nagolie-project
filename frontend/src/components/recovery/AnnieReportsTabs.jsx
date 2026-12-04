
import { useState, useEffect } from 'react';
import { useAuth } from '../../context/AuthContext';
import ReportsPanel from './ReportsPanel';
import ValuerPanel from './ValuerPanel';

const AnnieReportsTabs = () => {
  const [activeTab, setActiveTab] = useState('daily');
  const { user, userRole } = useAuth();

  const role = (userRole || user?.role || '').toLowerCase().trim();
  const username = (user?.username || '').toLowerCase().trim();

  const canResolveFlagged =
    ['valuer', 'director'].includes(role) || username === 'annie';

  useEffect(() => {
    if (sessionStorage.getItem('reportJumpToDate')) {
      setActiveTab('daily');
    }
  }, []);

  useEffect(() => {
    const handler = (e) => {
      if (e.detail?.date) setActiveTab('daily');
    };

    window.addEventListener('reportJump', handler);
    return () => window.removeEventListener('reportJump', handler);
  }, []);

  return (
    <div>
      <ul className="nav nav-tabs mb-4">
        <li className="nav-item">
          <button
            className={`nav-link ${activeTab === 'daily' ? 'active' : ''}`}
            onClick={() => setActiveTab('daily')}
          >
            Daily Loan Reports
          </button>
        </li>

        <li className="nav-item">
          <button
            className={`nav-link ${activeTab === 'recovery' ? 'active' : ''}`}
            onClick={() => setActiveTab('recovery')}
          >
            Recovery Report
          </button>
        </li>
      </ul>

      {activeTab === 'daily' ? (
        <ReportsPanel />
      ) : (
        <ValuerPanel
          editable={false}
          monitorMode={true}
        />
      )}
    </div>
  );
};

export default AnnieReportsTabs;
