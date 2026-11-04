import { useEffect, useRef, useState } from 'react';
import { useDialogFocus } from './useDialogFocus';
import { Check, Clock3, LoaderCircle, Plus, Trash2, X } from 'lucide-react';
import { api, dateLabel, post } from './api';
import AssetPicker from './AssetPicker';
import StudioSelect from './StudioSelect';
import type { Instrument, Portfolio, PortfolioTransaction, Version } from './types';
import { getLocale } from './i18n';

const parseWeight = (value: string) => Number(value.replace(',', '.'));
const formatWeight = (value: number) => value.toLocaleString(getLocale(), {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const formatInputCapital = (value: number) => value.toLocaleString(getLocale(), {
  minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: false,
});
const localDate = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
const defaultPurchaseDate = () => {
  const date = new Date();
  date.setFullYear(date.getFullYear() - 1);
  return localDate(date);
};
const usd = (value: number) => new Intl.NumberFormat(getLocale(), {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2,
}).format(value);

export function Modal({
  title,
  subtitle,
  children,
  onClose,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  onClose: () => void;
}) {
  const modalRef = useRef<HTMLElement>(null);
  useDialogFocus(modalRef, onClose);
  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section ref={modalRef} role="dialog" aria-modal="true" aria-label={title} className="modal">
        <header>
          <div>
            <span className="eyebrow">YOUR WORKSPACE</span>
            <h2>{title}</h2>
            {subtitle && <p>{subtitle}</p>}
          </div>
          <button className="icon-button" aria-label="Close" onClick={onClose}>
            <X size={20} />
          </button>
        </header>
        {children}
      </section>
    </div>
  );
}
export function PortfolioDialog({
  portfolio,
  instruments,
  onSaved,
  onClose,
}: {
  portfolio: Portfolio | null;
  instruments: Instrument[];
  onSaved: (p: Portfolio) => Promise<void>;
  onClose: () => void;
}) {
  const [name, setName] = useState(portfolio?.name || '');
  const [purchaseDate, setPurchaseDate] = useState(portfolio ? portfolio.latest_version.purchase_date || '' : defaultPurchaseDate());
  const [initialCapital, setInitialCapital] = useState(() => formatInputCapital(Number(portfolio?.latest_version.initial_capital || 10000)));
  const [rows, setRows] = useState(
    portfolio
      ? portfolio.latest_version.allocations.map((a) => ({
          id: a.instrument_id,
          symbol: a.symbol,
          weight: formatWeight(Number(a.weight) * 100),
        }))
      : instruments
          .filter((i) => ['AAPL', 'MSFT'].includes(i.symbol))
          .map((i) => ({ id: i.id, symbol: i.symbol, weight: formatWeight(50) })),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const totalCents = rows.reduce((sum, row) => sum + (Math.round(parseWeight(row.weight || '0') * 100) || 0), 0);
  const total = totalCents / 100;
  const capital = parseWeight(initialCapital);
  const cashAmount = Number.isFinite(capital) ? capital * Math.max(0, 1 - totalCents / 10000) : NaN;
  async function save() {
    setError('');
    if ((!portfolio && !purchaseDate) || (purchaseDate && (purchaseDate < '2018-01-01' || purchaseDate > localDate(new Date())))) {
      setError('Choose a purchase date between 2018 and today.');
      return;
    }
    if (!/^\d+(?:[.,]\d{1,2})?$/.test(initialCapital) || !Number.isFinite(capital) || capital <= 0 || capital > 1_000_000_000) {
      setError('Starting capital must be greater than $0 and no more than $1,000,000,000.');
      return;
    }
    if (
      !rows.length ||
      rows.some(
        (row) => !row.id || !/^\d+(?:[.,]\d{1,2})?$/.test(row.weight) || parseWeight(row.weight) <= 0,
      ) ||
      totalCents <= 0 || totalCents > 10000
    ) {
      setError('Each weight must be greater than 0 and the total must not exceed 100%.');
      return;
    }
    if (new Set(rows.map((row) => row.id)).size !== rows.length) {
      setError('Choose each asset only once.');
      return;
    }
    setBusy(true);
    try {
      const cents = rows.map((row) => Math.round(parseWeight(row.weight) * 100));
      const allocations = rows.map((row, i) => ({
        instrument_id: row.id,
        weight: (cents[i] / 10000).toFixed(10),
      }));
      const result = portfolio
        ? await api<Portfolio>('/portfolios/' + portfolio.id + '/configuration', {
            method: 'PUT',
            body: JSON.stringify({ expected_version: portfolio.current_version, purchase_date: purchaseDate || null, initial_capital: capital.toFixed(2), allocations }),
          })
        : await post<Portfolio>('/portfolios', { name, base_currency: 'USD', purchase_date: purchaseDate, initial_capital: capital.toFixed(2), allocations });
      await onSaved(result);
      onClose();
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Unable to save portfolio.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title={portfolio ? 'Portfolio settings' : 'Create portfolio'}
      subtitle={
        portfolio
          ? 'Saving creates a new version and preserves your history.'
          : 'Choose assets and set your weights to get started.'
      }
      onClose={onClose}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <label>
          Portfolio name
          <input
            autoFocus
            required
            maxLength={100}
            value={name}
            disabled={!!portfolio}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Default"
          />
        </label>
        <label>
          Purchase date
          <input type="date" min="2018-01-01" max={localDate(new Date())} required={!portfolio}
            value={purchaseDate} onChange={(event) => setPurchaseDate(event.target.value)} />
        </label>
        <label>
          Starting capital (USD)
          <input type="text" inputMode="decimal" value={initialCapital}
            onChange={(event) => setInitialCapital(event.target.value)}
            onBlur={() => { if (Number.isFinite(capital) && capital > 0) setInitialCapital(formatInputCapital(capital)); }} />
        </label>
        <p className="small-note">Chỉ chọn tài sản đang giao dịch trên Alpaca và có giá IEX trong 30 ngày gần đây.
          Tìm theo mã hoặc tên công ty. Lịch sử giá tại ngày mua vẫn cần được kiểm tra khi phân tích.</p>
        <div className="allocation-editor-heading">
          <span>Asset</span>
          <span>Weight (%)</span>
        </div>
        <div className="allocation-editor">
          {rows.map((row, index) => (
            <div className="allocation-editor-row" key={index}>
              <AssetPicker
                label={'Asset ' + (index + 1)}
                value={row.id}
                symbol={row.symbol}
                disabled={busy}
                excludedIds={rows.filter((_, i) => i !== index).map((item) => item.id)}
                onChange={(asset) => setRows((previous) => previous.map((item, i) =>
                  i === index ? { ...item, id: asset.id, symbol: asset.symbol } : item))}
              />
              <div className="percent-input">
                <input
                  aria-label={'Weight' + (index + 1)}
                  type="text"
                  inputMode="decimal"
                  value={row.weight}
                  onChange={(e) => {
                    if (/^\d{0,3}(?:[.,]\d{0,2})?$/.test(e.target.value))
                      setRows(rows.map((item, i) => i === index ? { ...item, weight: e.target.value } : item));
                  }}
                  onBlur={() => {
                    const value = parseWeight(row.weight);
                    if (row.weight && Number.isFinite(value))
                      setRows((previous) => previous.map((item, i) => i === index ? { ...item, weight: formatWeight(value) } : item));
                  }}
                />
                <span>%</span>
              </div>
              <button
                type="button"
                className="icon-button"
                aria-label={'Remove asset' + (index + 1)}
                onClick={() => setRows(rows.filter((_, i) => i !== index))}
              >
                <Trash2 size={15} />
              </button>
            </div>
          ))}
        </div>
        <div className="allocation-editor-bottom">
          <button
            type="button"
            className="text-button"
            disabled={busy || rows.length >= 100}
            onClick={() =>
              setRows([
                ...rows,
                {
                  id: '',
                  symbol: '',
                  weight: formatWeight(0),
                },
              ])
            }
          >
            <Plus size={15} />
            Add asset
          </button>
          <span className={'allocation-total ' + (total > 0 && total <= 100 ? 'valid' : '')}>
            {total > 0 && total <= 100 && <Check size={14} />}Assets{' '}
            {Number.isFinite(total)
              ? formatWeight(total)
              : '—'}
            %
          </span>
        </div>
        <p className="small-note">
          Remaining {Number.isFinite(total) ? formatWeight(Math.max(0, 100 - total)) : '—'}% stays as USD cash
          {Number.isFinite(cashAmount) ? ` (${usd(cashAmount)} at purchase)` : ''}. Asset weights are not normalized.
        </p>
        {error && (
          <div className="inline-error" role="alert">
            {error}
          </div>
        )}
        <div className="modal-actions">
          <button type="button" className="button outline" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={busy}>
            {busy ? <LoaderCircle className="spin" size={15} /> : <Check size={15} />}Save portfolio
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function TransactionsDialog({ portfolio, onSaved, onClose }: {
  portfolio: Portfolio;
  onSaved: (portfolio: Portfolio) => Promise<void>;
  onClose: () => void;
}) {
  const [rows, setRows] = useState<PortfolioTransaction[]>(portfolio.latest_version.transactions || []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const assets = portfolio.latest_version.allocations;
  const [preview, setPreview] = useState<{ cash: number | null; shares: Record<string, number>; portfolio_value: number | null; as_of: string } | null>(null);
  const update = (index: number, patch: Partial<PortfolioTransaction>) => {
    setPreview(null);
    setRows((current) => current.map((row, i) => i === index ? { ...row, ...patch } : row));
  };
  async function showPreview() {
    setBusy(true);
    setError('');
    try {
      setPreview(await post('/portfolios/' + portfolio.id + '/transactions/preview',
        { expected_version: portfolio.current_version, transactions: rows }));
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Unable to preview transactions.'); }
    finally { setBusy(false); }
  }
  async function save() {
    setError('');
    if (rows.some((row) => !row.instrument_id || !row.date || row.date < (portfolio.latest_version.purchase_date || '') ||
        row.date > localDate(new Date()) || !/^\d+(?:\.\d{1,6})?$/.test(row.quantity) || Number(row.quantity) <= 0 ||
        !/^\d+(?:\.\d{1,4})?$/.test(row.price) || Number(row.price) <= 0 ||
        !/^\d+(?:\.\d{1,2})?$/.test(row.fee) || Number(row.fee) < 0)) {
      setError('Check dates, assets, quantity, fill price and fees. Dates must follow the portfolio purchase date.');
      return;
    }
    setBusy(true);
    try {
      const result = await api<Portfolio>('/portfolios/' + portfolio.id + '/transactions', {
        method: 'PUT',
        body: JSON.stringify({ expected_version: portfolio.current_version, transactions: rows }),
      });
      await onSaved(result);
      onClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to save transactions.');
    } finally { setBusy(false); }
  }
  return <Modal title="Portfolio transactions" subtitle="Paper trades use your entered fill prices. Trades on non-trading days execute at the next available close." onClose={onClose}>
    <div className="transaction-editor">
      {rows.map((row, index) => <div className="transaction-editor-row" key={index}>
        <label>Date<input type="date" min={portfolio.latest_version.purchase_date || '2018-01-01'} max={localDate(new Date())} value={row.date} onChange={(event) => update(index, { date: event.target.value })} /></label>
        <label>Asset<StudioSelect label={'Transaction asset ' + (index + 1)} value={row.instrument_id} options={assets.map((asset) => ({ value: asset.instrument_id, label: asset.symbol }))} onChange={(value) => update(index, { instrument_id: value })} /></label>
        <label>Action<StudioSelect label={'Transaction action ' + (index + 1)} value={row.side} options={[{ value: 'BUY', label: 'Buy' }, { value: 'SELL', label: 'Sell' }]} onChange={(value) => update(index, { side: value as 'BUY' | 'SELL' })} /></label>
        <label>Quantity<input type="number" min="0.000001" step="0.000001" value={row.quantity} onChange={(event) => update(index, { quantity: event.target.value })} /></label>
        <label>Fill price (USD)<input type="number" min="0.0001" step="0.0001" value={row.price} onChange={(event) => update(index, { price: event.target.value })} /></label>
        <label>Fee (USD)<input type="number" min="0" step="0.01" value={row.fee} onChange={(event) => update(index, { fee: event.target.value })} /></label>
        <button type="button" className="icon-button" aria-label={'Remove transaction ' + (index + 1)} onClick={() => { setRows(rows.filter((_, i) => i !== index)); setPreview(null); }}><Trash2 size={16} /></button>
      </div>)}
      <button type="button" className="button outline" onClick={() => { setRows([...rows, { date: localDate(new Date()), instrument_id: assets[0]?.instrument_id || '', side: 'BUY', quantity: '1', price: '1', fee: '0' }]); setPreview(null); }}><Plus size={16} /> Add transaction</button>
      <p className="small-note">Trades are applied in date order. For trades on the same date, the row order is used. Available cash and shares are checked before saving.</p>
      <button type="button" className="button outline" disabled={busy} onClick={() => void showPreview()}>Preview holdings</button>
      {preview && <div className="transaction-preview"><strong>At {dateLabel(preview.as_of)}</strong>{preview.portfolio_value == null ? <span>No additional trades. Initial holdings remain unchanged.</span> : <><span>Portfolio value: {usd(preview.portfolio_value)}</span><span>USD cash: {usd(preview.cash!)}</span>{Object.entries(preview.shares).map(([symbol, quantity]) => <span key={symbol}>{symbol}: {quantity.toFixed(6)} shares</span>)}</>}</div>}
      {error && <p className="inline-error" role="alert">{error}</p>}
      <div className="modal-actions"><button className="button outline" onClick={onClose}>Cancel</button><button className="button" disabled={busy} onClick={() => void save()}>{busy ? 'Validating…' : 'Save transactions'}</button></div>
    </div>
  </Modal>;
}
export function HistoryDialog({
  portfolio,
  onView,
  onClose,
  actionLabel = 'View analysis →',
}: {
  portfolio: Portfolio;
  onView: (version: Version) => void;
  onClose: () => void;
  actionLabel?: string;
}) {
  const [versions, setVersions] = useState<Version[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    api<Version[]>('/portfolios/' + portfolio.id + '/versions')
      .then(setVersions)
      .catch((e) => setError(e.message));
  }, [portfolio.id]);
  async function view(number: number) {
    try {
      const version = await api<Version>('/portfolios/' + portfolio.id + '/versions/' + number);
      onView(version);
      onClose();
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Unable to load version.');
    }
  }
  return (
    <Modal
      title="Version history"
      subtitle={portfolio.name + '· Each version preserves its saved weights.'}
      onClose={onClose}
    >
      <div className="history-list">
        {versions.map((version) => (
          <button key={version.id} onClick={() => void view(version.version_number)}>
            <span className="history-icon">
              <Clock3 size={18} />
            </span>
            <span>
              <strong>
                Version {version.version_number}
                {version.version_number === portfolio.current_version ? '· Current' : ''}
              </strong>
              <small>
                {dateLabel(version.created_at.slice(0, 10))} ·{' '}
                {new Date(version.created_at).toLocaleTimeString(getLocale(), {
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </small>
            </span>
            <span className="text-button">{actionLabel}</span>
          </button>
        ))}
      </div>
      {error && <div className="inline-error">{error}</div>}
      <p className="small-note">Viewing a version does not change your current configuration.</p>
    </Modal>
  );
}
export function RenameDialog({
  portfolio,
  onSaved,
  onClose,
}: {
  portfolio: Portfolio;
  onSaved: (p: Portfolio) => Promise<void>;
  onClose: () => void;
}) {
  const [name, setName] = useState(portfolio.name);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit() {
    setBusy(true);
    try {
      const result = await api<Portfolio>('/portfolios/' + portfolio.id, {
        method: 'PATCH',
        body: JSON.stringify({
          name,
          description: portfolio.description,
          expected_version: portfolio.current_version,
        }),
      });
      await onSaved(result);
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to rename.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="Rename portfolio" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <label>
          Portfolio name
          <input
            autoFocus
            required
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <p className="small-note">
          Create a new version with the same weights to preserve changes from other devices.
        </p>
        {error && <div className="inline-error">{error}</div>}
        <div className="modal-actions">
          <button type="button" className="button outline" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={busy}>
            Save name
          </button>
        </div>
      </form>
    </Modal>
  );
}
