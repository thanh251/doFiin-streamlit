import { useEffect, useState } from 'react';
import type { CSSProperties, ReactNode } from 'react';
import {
  ArrowDownRight,
  ArrowUpRight,
  CircleHelp,
  FlaskConical,
  Play,
} from 'lucide-react';
import { AllocationChart, COLORS, FactorChart, TimeChart } from './charts';
import StudioSelect from './StudioSelect';
import { ResearchWidget, ReturnHistogram, useResearch } from './ResearchWidgets';
import { AllocationComparison, usePortfolioSimulation } from './PortfolioSimulation';
import IntradayGrowth from './IntradayGrowth';
import type { IntradayRange } from './IntradayGrowth';
import { dateLabel, money, number, percent, post } from './api';
import { getLocale } from './i18n';
import type { Presentation, SectionAppearance, SectionFunctions } from './preferences';
import type { Analysis, Backtest, LayoutConfig, LiveGrowth, Page, Point, Version } from './types';

export const TITLES: Record<string, string> = {
  growth: 'Cumulative growth',
  allocation: 'Current weights',
  allocation_comparison: 'Current vs Max Sharpe allocation',
  rolling_beta: 'Beta cuốn chiếu so với chuẩn',
  return_distribution: 'Phân phối lợi nhuận ngày',
  asset_signals: 'Tín hiệu của từng cổ phiếu',
  aggregate_signal: 'Tín hiệu tổng hợp danh mục',
  regime_map: 'Trạng thái thị trường và quyết định',
  proxy_factors: 'Mức nhạy với các biến đại diện',
  factor_rolling: 'Beta, Alpha và mức liên hệ momentum',
  beta_heatmap: 'Bản đồ nhiệt Beta và xếp hạng',
  active_return: 'Tăng trưởng tương đối so với SPY',
  assets: 'Contribution by asset',
  drawdown: 'Drawdown over time',
  correlation: 'Relationships between assets',
  volatility: 'Volatility over time',
  moving_average: 'Moving average crossover',
  signal_history: 'Recent states',
  backtest_growth: 'Growth comparison',
  backtest_trades: 'Simulated trades',
  beta: 'Market sensitivity',
  momentum: '12–1 momentum',
  factor_table: 'Factors by asset',
};
export const ORDERS: Record<Page, string[]> = {
  portfolio: ['growth', 'allocation_comparison', 'allocation', 'assets'],
  risk: ['correlation', 'drawdown', 'volatility', 'rolling_beta', 'return_distribution'],
  signals: ['moving_average', 'signal_history', 'asset_signals', 'aggregate_signal'],
  backtest: ['backtest_growth', 'backtest_trades', 'regime_map'],
  factors: ['beta', 'momentum', 'factor_table', 'proxy_factors', 'factor_rolling', 'beta_heatmap', 'active_return'],
};
function isDarkBackground(background?: string): boolean {
  if (!background || !/^#[0-9a-f]{6}$/i.test(background)) return false;
  const luminance = [1, 3, 5]
    .map((index) => parseInt(background.slice(index, index + 2), 16) / 255)
    .map((channel) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4)
    .reduce((sum, channel, index) => sum + channel * [0.2126, 0.7152, 0.0722][index], 0);
  return luminance < 0.2;
}
export function defaultLayout(page: Page): LayoutConfig {
  return {
    order: [...ORDERS[page]],
    tablet_order: [...ORDERS[page]],
    mobile_order: [...ORDERS[page]],
    hidden: [],
    titles: {},
    density: 'comfortable',
    chart_style: 'area',
  };
}
export function Metric({
  label,
  value,
  detail,
  positive,
}: {
  label: string;
  value: string;
  detail: string;
  positive?: boolean;
}) {
  return (
    <div className="metric">
      <div className="metric-label">
        {label}
        <CircleHelp size={12} aria-hidden="true" />
      </div>
      <strong className={positive === true ? 'positive' : positive === false ? 'negative' : ''}>
        {value}
      </strong>
      <span className="metric-detail">{detail}</span>
    </div>
  );
}
export function Legend({ items }: { items: { name: string; color: string }[] }) {
  return (
    <div className="chart-legend">
      {items.map((item) => (
        <span key={item.name}>
          <i style={{ background: item.color }} />
          {item.name}
        </span>
      ))}
    </div>
  );
}
export type BacktestForm = {
  strategy: string;
  initial_capital: number;
  fee_bps: number;
  slippage_bps: number;
  rebalance_frequency: string;
};
export const DEFAULT_BACKTEST: BacktestForm = {
  strategy: 'MA_CROSSOVER',
  initial_capital: 10000,
  fee_bps: 10,
  slippage_bps: 5,
  rebalance_frequency: 'MONTHLY',
};
type Props = {
  page: Page;
  analysis: Analysis;
  portfolioVersion?: Version;
  layout: LayoutConfig;
  viewport?: 'desktop' | 'tablet' | 'mobile';
  backtest: Backtest | null;
  btBusy: boolean;
  btForm: BacktestForm;
  setBtForm: (form: BacktestForm) => void;
  onBacktest: () => void;
  onOptimize: (proposal?: { weights: { symbol: string; weight: string }[]; estimated_sharpe: number | null; warning: string; max_weight: number; minimum_cash: number; excluded_symbols: string[] }) => void;
  preview?: boolean;
  selectedSection?: string;
  controls?: ReactNode;
  presentation?: Presentation;
  sectionAppearance?: Record<string, SectionAppearance>;
  sectionFunctions?: SectionFunctions;
  btStale?: boolean;
  liveGrowth?: LiveGrowth | null;
  liveSecondView?: boolean;
  intradayRange?: IntradayRange | null;
  liveSamples?: Point[];
};
export function Dashboard({
  page,
  analysis,
  portfolioVersion,
  layout,
  viewport,
  backtest,
  btBusy,
  btForm,
  setBtForm,
  onBacktest,
  onOptimize,
  preview = false,
  selectedSection,
  controls,
  presentation,
  sectionAppearance,
  sectionFunctions,
  btStale = false,
  liveGrowth = null,
  liveSecondView = false,
  intradayRange = null,
  liveSamples = [],
}: Props) {
  const [deviceViewport, setDeviceViewport] = useState<'desktop' | 'tablet' | 'mobile'>(() => {
    if (typeof window === 'undefined') return 'desktop';
    return window.innerWidth <= 760 ? 'mobile' : window.innerWidth < 1200 ? 'tablet' : 'desktop';
  });
  useEffect(() => {
    if (viewport) return;
    const update = () => setDeviceViewport(window.innerWidth <= 760 ? 'mobile' : window.innerWidth < 1200 ? 'tablet' : 'desktop');
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, [viewport]);
  const sectionOrder = (viewport || deviceViewport) === 'mobile' ? layout.mobile_order : (viewport || deviceViewport) === 'tablet' ? layout.tablet_order : layout.order;
  const { metrics: m, series, factors, signals, correlation, metadata } = analysis.result;
  const betaBenchmarkId = sectionFunctions?.rolling_beta?.benchmarkPortfolioId;
  const betaOverrideKey = betaBenchmarkId && betaBenchmarkId !== metadata.benchmark_portfolio_id ? `${analysis.id}:${betaBenchmarkId}` : '';
  const [betaOverride, setBetaOverride] = useState<{ key: string; result: Analysis['result'] } | null>(null);
  const [betaOverrideError, setBetaOverrideError] = useState('');
  useEffect(() => {
    if (page !== 'risk' || !betaOverrideKey || !betaBenchmarkId) return;
    let active = true;
    setBetaOverrideError('');
    post<{ analysis: Analysis['result'] }>('/studio-preview', {
      analysis: {
        portfolio_version_id: analysis.portfolio_version_id,
        benchmark_portfolio_id: betaBenchmarkId,
        source: metadata.source,
        start_date: metadata.first_date,
        end_date: metadata.last_date,
        risk_free_rate: metadata.risk_free_rate,
        short_window: signals.short_window,
        long_window: signals.long_window,
      },
    }).then((result) => { if (active) setBetaOverride({ key: betaOverrideKey, result: result.analysis }); })
      .catch((error) => { if (active) setBetaOverrideError(error instanceof Error ? error.message : 'Benchmark analysis unavailable.'); });
    return () => { active = false; };
  }, [page, betaOverrideKey, betaBenchmarkId, analysis.portfolio_version_id, metadata.source, metadata.first_date, metadata.last_date, metadata.risk_free_rate, signals.short_window, signals.long_window]);
  const research = useResearch(analysis.id, page === 'factors' || page === 'backtest');
  const simulation = usePortfolioSimulation(analysis.id, page === 'portfolio', factors.length, sectionFunctions?.allocation_comparison);
  const tradeRules = sectionFunctions?.backtest_trades;
  const [tradeScenario, setTradeScenario] = useState<{ key: string; result: Backtest['result'] } | null>(null);
  const [tradeScenarioError, setTradeScenarioError] = useState('');
  const tradeScenarioKey = JSON.stringify([analysis.id, tradeRules, btForm.initial_capital]);
  useEffect(() => {
    if (page !== 'backtest' || !tradeRules) return;
    let active = true;
    setTradeScenarioError('');
    post<Backtest['result']>(`/analysis-runs/${analysis.id}/trade-scenario`, {
      strategy: tradeRules.strategy,
      initial_capital: btForm.initial_capital,
      fee_bps: tradeRules.feeBps,
      slippage_bps: tradeRules.slippageBps,
      rebalance_frequency: tradeRules.rebalanceFrequency,
    }).then((result) => { if (active) setTradeScenario({ key: tradeScenarioKey, result }); })
      .catch((error) => { if (active) setTradeScenarioError(error instanceof Error ? error.message : 'Trade scenario unavailable.'); });
    return () => { active = false; };
  }, [page, analysis.id, tradeScenarioKey]);
  const historicalGrowth = analysis.result.growth_series?.length ? analysis.result.growth_series : series;
  const liveChartPoint = liveGrowth?.point && series.length && historicalGrowth.length
    ? {
      ...liveGrowth.point,
      portfolio: liveGrowth.point.portfolio * Number(historicalGrowth.at(-1)?.portfolio) / Number(series.at(-1)?.portfolio),
      benchmark: liveGrowth.point.benchmark * Number(historicalGrowth.at(-1)?.benchmark) / Number(series.at(-1)?.benchmark),
    }
    : liveGrowth?.point;
  const growthSeries = liveGrowth?.point && page === 'portfolio'
    ? [...historicalGrowth.filter((point) => point.date !== liveChartPoint?.date), liveChartPoint!]
    : historicalGrowth;
  const hasTransactions = !!portfolioVersion?.transactions?.length;
  const showLiveSeconds = page === 'portfolio' && liveSecondView && !hasTransactions;
  const startingCapital = Number(portfolioVersion?.initial_capital || 10000);
  const cashWeight = Math.max(0, 1 - factors.reduce((total, asset) => total + asset.weight, 0));
  const usdAmount = (value: number) => new Intl.NumberFormat(getLocale(), {
    style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2,
  }).format(value);
  const areaFor = (key: string) => (sectionAppearance?.[key]?.chartStyle ?? layout.chart_style) === 'area';
  const widgets: Record<string, ReactNode> = {};
  widgets.growth = (
    <>
      {page === 'portfolio' && intradayRange && !hasTransactions ? <IntradayGrowth key={`${analysis.id}:${intradayRange}`} runId={analysis.id} range={intradayRange} benchmark={metadata.benchmark} area={areaFor('growth')} /> : <>
      <div className="growth-meta">
        <span>
          Cumulative
          <br />
          100 at the start
        </span>
        <span>
          {showLiveSeconds ? liveSamples.length : growthSeries.length}
          <br />
          {showLiveSeconds ? 'live samples' : 'sessions'}
        </span>
        {liveGrowth?.point && <span>Live · IEX<br />{new Date(liveGrowth.as_of || '').toLocaleTimeString()}</span>}
      </div>
      {showLiveSeconds && liveSamples.length === 0 ? (
        <div className="growth-live-wait" role="status">{liveGrowth?.as_of && Date.now() - Date.parse(liveGrowth.as_of) >= 30_000
          ? 'No recent IEX trades. Live updates resume when the market is open.'
          : 'Waiting for Alpaca IEX trades…'}</div>
      ) : <TimeChart
        data={showLiveSeconds ? liveSamples : growthSeries}
        lines={[
          { key: 'portfolio', name: 'Portfolio', color: 'var(--chart-accent, #0f172a)' },
          { key: 'benchmark', name: metadata.benchmark, color: '#64748b' },
        ]}
        area={areaFor('growth')}
        timeScale={showLiveSeconds ? 'second' : 'day'}
        rangeControls={preview}
      />}
      </>}
      <Legend
        items={[
          { name: 'Portfolio', color: 'var(--chart-accent, #0f172a)' },
          { name: metadata.benchmark, color: '#64748b' },
        ]}
      />
      {showLiveSeconds && <p className="small-note">Alpaca IEX trades are sampled every second when new trades arrive. Gaps are normal outside active market trading.</p>}
    </>
  );
  widgets.allocation_comparison = <AllocationComparison shared={simulation} reviewDisabled={preview} onReview={(data) => {
    if (!data.optimized) return;
    onOptimize({
      weights: data.symbols.map((symbol, index) => ({ symbol, weight: data.optimized!.weights[index].toFixed(10) })),
      estimated_sharpe: data.optimized.sharpe,
      warning: 'Proposal follows the section constraints and historical model. Review before saving.',
      max_weight: data.max_weight,
      minimum_cash: data.minimum_cash,
      excluded_symbols: data.excluded_symbols,
    });
  }} />;

  widgets.allocation = (
    <>
      <AllocationChart factors={factors} />
      <div className="allocation-list">
        {factors.map((asset, i) => (
          <div key={asset.symbol}>
            <span>
              <i style={{ background: COLORS[i % COLORS.length] }} />
              {asset.symbol}
            </span>
            <strong>{percent(asset.weight, 0)}</strong>
          </div>
        ))}
        {factors.reduce((total, asset) => total + asset.weight, 0) < 1 - 1e-9 && (
          <div>
            <span><i style={{ background: '#cbd5e1' }} />USD cash</span>
            <strong>{percent(1 - factors.reduce((total, asset) => total + asset.weight, 0), 0)}</strong>
          </div>
        )}
      </div>
      <div className="small-note">
        {portfolioVersion?.purchase_date ? `Purchased ${dateLabel(portfolioVersion.purchase_date)} · ` : ''}
        Starting capital {usdAmount(startingCapital)} · USD cash {hasTransactions ? percent(cashWeight, 1) + ' of current value' : usdAmount(startingCapital * cashWeight)}{portfolioVersion?.purchase_date && !hasTransactions ? ' at purchase' : ''}.
      </div>
    </>
  );
  widgets.assets = (
    <>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>SYMBOL</th>
              <th>WEIGHT</th>
              <th>RETURN</th>
              <th>CONTRIB.</th>
            </tr>
          </thead>
          <tbody>
            {factors.map((asset) => (
              <tr key={asset.symbol}>
                <td>
                  <strong>{asset.symbol}</strong>
                </td>
                <td>{percent(asset.weight)}</td>
                <td className={(asset.period_return ?? 0) >= 0 ? 'positive' : 'negative'}>
                  {percent(asset.period_return)}
                </td>
                <td>
                  <strong>
                    {asset.period_return == null
                      ? '—'
                      : percent(asset.contribution ?? asset.weight * asset.period_return)}
                  </strong>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
  widgets.drawdown = (
    <>
      <div className="chart-topline">
        <div>
          <span className="micro-label">MAX DRAWDOWN</span>
          <strong className="negative">{percent(m.max_drawdown)}</strong>
        </div>
        <span className="subtle">Change since the previous peak</span>
      </div>
      <TimeChart
        data={series}
        lines={[{ key: 'drawdown', name: 'Portfolio', color: 'var(--chart-accent, #475569)' }, {key: 'benchmark_drawdown', name: metadata.benchmark, color: '#94a3b8'}]}
        kind="percent"
        area={areaFor('drawdown')}
      />
    </>
  );
  widgets.correlation = (
    <>
      <p className="card-description">Relationships between assets, from −1 to +1.</p>
      <div className="correlation-scroll">
        <div
          className="correlation-matrix"
          style={{
            gridTemplateColumns:
              '44px repeat(' + correlation.symbols.length + ', minmax(45px, 1fr))',
          }}
        >
          <span />
          {correlation.symbols.map((s) => (
            <span key={s} className="matrix-label">
              {s}
            </span>
          ))}
          {correlation.symbols.map((s, i) => (
            <div className="matrix-row" key={s}>
              <span className="matrix-label">{s}</span>
              {correlation.matrix[i].map((v, j) => (
                <span
                  key={j}
                  className="matrix-value"
                  style={{
                    background:
                      v == null
                        ? '#f8fafc'
                        : v < 0
                          ? '#e5d4c8'
                          : 'rgba(27,76,57,' + (0.14 + Math.abs(v) * 0.86) + ')',
                    color: v != null && v > 0.55 ? '#fff' : '#334155',
                  }}
                >
                  {number(v)}
                </span>
              ))}
            </div>
          ))}
        </div>
      </div>
      <div className="matrix-scale">
        <span>Less correlated</span>
        <i />
        <span>Move together</span>
      </div>
    </>
  );
  widgets.volatility = (
    <>
      <Legend items={[{ name: '20-session volatility', color: 'var(--chart-accent, #0f172a)' }]} />
      <TimeChart
        data={series}
        lines={[
          {
            key: 'volatility',
            name: 'Annualized volatility',
            color: 'var(--chart-accent, #0f172a)',
          },
          {key: 'benchmark_volatility', name: metadata.benchmark, color: '#94a3b8'},
        ]}
        kind="percent"
        height={225}
        area={areaFor('volatility')}
      />
    </>
  );
  const betaWindow = sectionFunctions?.rolling_beta?.window ?? 20;
  const betaSource = betaOverrideKey ? (betaOverride?.key === betaOverrideKey ? betaOverride.result : null) : analysis.result;
  const betaInputSeries = betaSource?.series ?? [];
  const betaSeries = betaWindow === 20 ? betaInputSeries : betaInputSeries.map((point, index) => {
    if (index < betaWindow) return { ...point, rolling_beta: null };
    const returns = betaInputSeries.slice(index - betaWindow, index + 1).map((item, position, items) => position === 0 ? null : [
      Number(item.portfolio) / Number(items[position - 1].portfolio) - 1,
      Number(item.benchmark) / Number(items[position - 1].benchmark) - 1,
    ]).slice(1) as number[][];
    const portfolioMean = returns.reduce((sum, item) => sum + item[0], 0) / returns.length;
    const benchmarkMean = returns.reduce((sum, item) => sum + item[1], 0) / returns.length;
    const variance = returns.reduce((sum, item) => sum + (item[1] - benchmarkMean) ** 2, 0);
    const covariance = returns.reduce((sum, item) => sum + (item[0] - portfolioMean) * (item[1] - benchmarkMean), 0);
    return { ...point, rolling_beta: variance > 1e-15 ? covariance / variance : null };
  });
  widgets.rolling_beta = betaOverrideError ? <p className="inline-error" role="alert">{betaOverrideError}</p> : betaSource ? <><p className="card-description">Beta so với {betaSource.metadata.benchmark}, cửa sổ {betaWindow} phiên.</p>{betaInputSeries.length <= betaWindow ? <p className="small-note">Not enough sessions in this period for the selected beta window.</p> : <TimeChart data={betaSeries} area={false} lines={[{key: 'rolling_beta', name: `Beta ${betaWindow} phiên`, color: '#365c52'}]} />}</> : <p className="card-description" role="status">Calculating beta against the selected benchmark…</p>;
  widgets.return_distribution = <ReturnHistogram data={analysis.result.return_distribution || []} />;
  widgets.asset_signals = <div className="table-wrap"><table><thead><tr><th>Cổ phiếu</th><th>MA ngắn</th><th>MA dài</th><th>Tín hiệu</th></tr></thead><tbody>{signals.asset_signals?.map((row) => <tr key={row.symbol}><td>{row.symbol}</td><td>{number(row.short_ma)}</td><td>{number(row.long_ma)}</td><td>{row.signal == null ? 'Chưa đủ dữ liệu' : row.signal ? 'Tích cực (1)' : 'Không tích cực (0)'}</td></tr>)}</tbody></table></div>;
  const aggregateRules = sectionFunctions?.aggregate_signal;
  const aggregateSymbols = aggregateRules?.symbols?.length ? aggregateRules.symbols.filter((symbol) => factors.some((factor) => factor.symbol === symbol)) : factors.map((factor) => factor.symbol);
  const aggregateSeries = aggregateRules && signals.series?.some((point) => point.votes)
    ? signals.series.map((point) => {
      const votes = aggregateSymbols.map((symbol) => ({ vote: point.votes?.[symbol], weight: aggregateRules.weighting === 'portfolio' ? factors.find((factor) => factor.symbol === symbol)?.weight ?? 0 : 1 }));
      const ready = votes.length > 0 && votes.every((item) => item.vote != null);
      const totalWeight = votes.reduce((sum, item) => sum + item.weight, 0);
      const share = ready && totalWeight > 0 ? votes.reduce((sum, item) => sum + Number(item.vote) * item.weight, 0) / totalWeight : null;
      return { ...point, share };
    }) : signals.series || [];
  const aggregateThreshold = aggregateRules?.threshold ?? 0.5;
  const latestAggregate = aggregateSeries.at(-1)?.share;
  widgets.aggregate_signal = <><p className="card-description">{aggregateRules?.weighting === 'portfolio' ? 'Tín hiệu được tính theo tỷ trọng tài sản' : 'Mỗi tài sản một phiếu'} · {aggregateSymbols.join(', ')} · ngưỡng tích cực {percent(aggregateThreshold, 0)}. Đây không phải xác suất giá tăng hoặc lệnh giao dịch thật.</p>{typeof latestAggregate === 'number' && <p className="small-note">Hiện tại: {percent(latestAggregate)} · {latestAggregate >= aggregateThreshold ? 'Tích cực' : 'Chưa đạt ngưỡng'}</p>}<TimeChart data={aggregateSeries.map((point) => ({ date: point.date, share: point.share, threshold: aggregateThreshold }))} curve="stepAfter" area={false} kind="percent" lines={[{key: 'share', name: 'Tỷ lệ tín hiệu tích cực', color: '#365c52'}, {key: 'threshold', name: 'Ngưỡng tích cực', color: '#b7791f'}]} /></>;
  for (const key of ['proxy_factors', 'factor_rolling', 'beta_heatmap', 'active_return', 'regime_map']) widgets[key] = <ResearchWidget kind={key} state={research} backtest={backtest} />;
  widgets.moving_average = (
    <>
      <div className="chart-topline">
        <span className={'signal-badge ' + signals.current.toLowerCase()}>
          <i />
          {signals.current === 'BULLISH'
            ? 'Bullish'
            : signals.current === 'BEARISH'
              ? 'Bearish'
              : 'Neutral'}
        </span>
        <Legend
          items={[
            { name: 'MA' + signals.short_window, color: 'var(--chart-accent, #0f172a)' },
            { name: 'MA' + signals.long_window, color: '#94a3b8' },
          ]}
        />
      </div>
      <TimeChart
        data={series}
        lines={[
          {
            key: 'ma_short',
            name: 'MA' + signals.short_window,
            color: 'var(--chart-accent, #0f172a)',
          },
          { key: 'ma_long', name: 'MA' + signals.long_window, color: '#94a3b8' },
        ]}
        area={false}
        height={320}
      />
      <div className="small-note">
        Normalized to the portfolio. Signals describe historical context.
      </div>
    </>
  );
  widgets.signal_history = (
    <div className="signal-history">
      {signals.history.map((item) => (
        <div key={item.date}>
          <span>{dateLabel(item.date)}</span>
          <span className={'signal-badge ' + item.state.toLowerCase()}>
            {item.state === 'BULLISH'
              ? 'Bullish'
              : item.state === 'BEARISH'
                ? 'Bearish'
                : 'Neutral'}
          </span>
        </div>
      ))}
    </div>
  );
  widgets.beta = (
    <>
      <p className="card-description">
        Beta of each asset relative to {metadata.benchmark} during the selected period.
      </p>
      <FactorChart factors={factors} metric="beta" benchmark={metadata.benchmark} color={sectionAppearance?.beta?.chartColor} />
      <div className="small-note">Beta &gt; 1: more sensitive · Beta &lt; 1: less sensitive</div>
    </>
  );
  widgets.momentum = (
    <>
      <p className="card-description">12-month price change, excluding the most recent month.</p>
      <FactorChart factors={factors} metric="momentum" color={sectionAppearance?.momentum?.chartColor} />
      <div className="small-note">
        Requires at least 253 sessions of history, including the initialization period.
      </div>
    </>
  );
  widgets.factor_table = (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Asset</th>
            <th>Beta / {metadata.benchmark}</th>
            <th>Momentum 12–1</th>
            <th>Role in portfolio</th>
          </tr>
        </thead>
        <tbody>
          {factors.map((asset) => (
            <tr key={asset.symbol}>
              <td>
                <strong>{asset.symbol}</strong>
              </td>
              <td>{number(asset.beta)}</td>
              <td className={(asset.momentum ?? 0) >= 0 ? 'positive' : 'negative'}>
                {percent(asset.momentum)}
              </td>
              <td>
                {asset.beta == null
                  ? 'Insufficient data'
                  : asset.beta > 1
                    ? 'More sensitive to market moves'
                    : 'Less sensitive to market moves'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
  const b = backtest?.result;
  widgets.backtest_growth = b ? (
    <>
      <Legend
        items={[
          { name: 'Strategy after costs', color: 'var(--chart-accent, #0f172a)' },
          { name: `${metadata.benchmark} before costs`, color: '#94a3b8' },
        ]}
      />
      <TimeChart
        data={b.series}
        lines={[
          { key: 'strategy', name: 'Strategy', color: 'var(--chart-accent, #0f172a)' },
          { key: 'benchmark', name: metadata.benchmark, color: '#94a3b8' },
          ...(Object.keys(b.baseline_metrics || {}).length ? [{key: 'static', name: 'Danh mục tĩnh sau phí', color: '#b7791f'}] : []),
        ]}
        kind="money"
        area={areaFor('backtest_growth')}
        height={310}
      />
    </>
  ) : (
    <div className="empty-chart">
      <FlaskConical size={32} />
      <h4>Backtest a simple rule.</h4>
      <p>Configure and run a backtest to explore the results.</p>
      <button className="button primary" onClick={onBacktest} disabled={btBusy}>
        <Play size={15} />
        Run backtest
      </button>
    </div>
  );
  const tradeResult = tradeRules ? (tradeScenario?.key === tradeScenarioKey ? tradeScenario.result : null) : b;
  widgets.backtest_trades = tradeScenarioError ? <p className="inline-error" role="alert">{tradeScenarioError}</p> : tradeResult ? (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Execution date</th>
            <th>Action</th>
            <th>Turnover</th>
            <th>Total costs</th>
          </tr>
        </thead>
        <tbody>
          {tradeResult.trades
            .slice(-15)
            .reverse()
            .map((trade, i) => (
              <tr key={trade.date + i}>
                <td>{dateLabel(trade.date)}</td>
                <td>
                  <span className="tag">
                    {trade.action === 'INVEST'
                      ? 'Invest'
                      : trade.action === 'CASH'
                        ? 'Hold cash'
                        : 'Rebalance'}
                  </span>
                </td>
                <td>{money(trade.turnover)}</td>
                <td>{money(trade.cost)}</td>
              </tr>
            ))}
        </tbody>
      </table>
      {!tradeResult.trades.length && <p className="small-note">No trades in the selected period.</p>}
      {tradeRules && <p className="small-note">Section scenario: {tradeRules.strategy === 'BUY_AND_HOLD' ? 'Buy and hold' : 'MA crossover'} · fees {tradeRules.feeBps} bps · slippage {tradeRules.slippageBps} bps · {tradeResult.trades.length} trades · total costs {money(tradeResult.metrics.total_cost)}.</p>}
      <div className="small-note">
        Showing the latest 15 trades · Export CSV for the full history.
      </div>
    </div>
  ) : (
    <p className="card-description">{tradeRules ? 'Calculating section trade scenario…' : 'Trade history appears after running the backtest.'}</p>
  );
  let metrics: ReactNode;
  if (page === 'risk')
    metrics = (
      <>
        <Metric
          label="Annualized volatility"
          value={percent(m.annualized_volatility)}
          detail="Standard deviation of daily returns"
        />
        <Metric
          label="Max drawdown"
          value={percent(m.max_drawdown)}
          detail="Peak-to-trough decline in the period"
          positive={false}
        />
        <Metric
          label={`Beta vs ${metadata.benchmark}`}
          value={number(m.beta)}
          detail="Sensitivity to market movements"
        />
      </>
    );
  else if (page === 'factors')
    metrics = (
      <>
        <Metric
          label="Portfolio beta"
          value={number(m.beta)}
          detail={`Relative to ${metadata.benchmark} in this period`}
        />
        <Metric
          label="Momentum 12–1"
          value={percent(analysis.result.momentum_12_1)}
          detail="Excluding the latest month"
        />
        <Metric
          label="Annualized CAPM alpha"
          value={percent(m.capm_alpha)}
          detail="Adjusted for market beta"
        />
        <Metric
          label="Assets analyzed"
          value={String(factors.length)}
          detail="Same source and trading calendar"
        />
      </>
    );
  else if (page === 'signals')
    metrics = (
      <>
        <Metric
          label="Current state"
          value={
            signals.current === 'BULLISH'
              ? 'Bullish'
              : signals.current === 'BEARISH'
                ? 'Bearish'
                : 'Neutral'
          }
          detail="Based on a 0.5% MA difference"
          positive={signals.current === 'BULLISH' ? true : undefined}
        />
        <Metric
          label="Short-term MA"
          value={number(series.at(-1)?.ma_short as number)}
          detail={signals.short_window + ' sessions · Normalized index'}
        />
        <Metric
          label="Long-term MA"
          value={number(series.at(-1)?.ma_long as number)}
          detail={signals.long_window + ' sessions · Normalized index'}
        />
        <Metric
          label="Last observation"
          value={metadata.last_date.slice(8) + '/' + metadata.last_date.slice(5, 7)}
          detail={metadata.last_date.slice(0, 4) + '· Same portfolio dataset'}
        />
      </>
    );
  else if (page === 'backtest')
    metrics = (
      <>
        <Metric
          label="Strategy return"
          value={percent(b?.metrics.total_return)}
          detail="After fees and slippage"
          positive={(b?.metrics.total_return ?? 0) >= 0}
        />
        <Metric
          label="Final value"
          value={money(b?.metrics.final_value)}
          detail="Based on your simulated initial capital"
        />
        <Metric
          label="Max drawdown"
          value={percent(b?.metrics.max_drawdown)}
          detail="Including transaction costs"
          positive={false}
        />
        <Metric
          label="Total costs"
          value={money(b?.metrics.total_cost)}
          detail={String(b?.metrics.trade_count ?? 0) + ((b?.metrics.trade_count ?? 0) === 1 ? ' simulated trade' : ' simulated trades')}
        />
      </>
    );
  else
    metrics = (
      <>
        <Metric
          label="Portfolio return"
          value={percent(m.total_return)}
          detail={
            (m.excess_return !== null
              ? ((m.excess_return ?? 0) >= 0 ? '+' : '') + percent(m.excess_return)
              : '—') + ` vs ${metadata.benchmark}`
          }
        />
        <Metric
          label="Annualized volatility"
          value={percent(m.annualized_volatility)}
          detail="Annualized · 252 sessions"
        />
        <Metric
          label="Sharpe ratio"
          value={number(m.sharpe_ratio)}
          detail={`rf = ${percent(metadata.risk_free_rate)}`}
        />
      </>
    );
  return (
    <div
      className={'dashboard ' + (layout.density === 'compact' ? 'compact' : '')}
      style={
        presentation
          ? ({
              '--chart-accent': presentation.color,
              '--widget-corners': presentation.corners + 'px',
            } as CSSProperties)
          : undefined
      }
    >
      {page === 'backtest' && !preview && (
        <div className="backtest-config">
          <div className="config-intro">
            <FlaskConical size={18} />
            <div>
              <strong>Backtest settings</strong>
              <span>Uses the current analysis dataset</span>
            </div>
          </div>
          <div className="backtest-fields">
            <div className="backtest-select-field">
              <span>Strategy</span>
              <StudioSelect
                label="Strategy"
                value={btForm.strategy}
                onChange={(strategy) => setBtForm({ ...btForm, strategy })}
                options={[
                  { value: 'MA_CROSSOVER', label: `MA ${signals.short_window} / ${signals.long_window} crossover` },
                  { value: 'BUY_AND_HOLD', label: 'Buy and hold' },
                  { value: 'REGIME_SWITCHING', label: 'Chuyển trạng thái Tăng / Trung tính / Giảm' },
                ]}
              />
            </div>
            <label>
              Initial capital (USD)
              <input
                type="number"
                min={0.01}
                max={1e9}
                value={btForm.initial_capital}
                onChange={(e) => setBtForm({ ...btForm, initial_capital: Number(e.target.value) })}
              />
            </label>
            <label>
              Fees (bps)
              <input
                type="number"
                min={0}
                max={100}
                value={btForm.fee_bps}
                onChange={(e) => setBtForm({ ...btForm, fee_bps: Number(e.target.value) })}
              />
            </label>
            <label>
              Slippage (bps)
              <input
                type="number"
                min={0}
                max={100}
                value={btForm.slippage_bps}
                onChange={(e) => setBtForm({ ...btForm, slippage_bps: Number(e.target.value) })}
              />
            </label>
            <div className="backtest-select-field">
              <span>Rebalance</span>
              <StudioSelect
                label="Rebalance"
                value={btForm.rebalance_frequency}
                onChange={(rebalance_frequency) => setBtForm({ ...btForm, rebalance_frequency })}
                options={[{ value: 'MONTHLY', label: 'Monthly' }, { value: 'NONE', label: 'None' }]}
              />
            </div>
            <button className="button primary" disabled={btBusy} onClick={onBacktest}>
              <Play size={14} />
              {btBusy ? 'Running backtest…' : 'Run backtest'}
            </button>
          </div>
          {btStale && (
            <p className="small-note warning-text">
              Settings changed. Run again to update results. 100 bps = 1%.
            </p>
          )}
        </div>
      )}
      <div className="metrics-strip">{metrics}</div>
      {controls}
      <div className="widgets-grid">
        {sectionOrder
          .filter((key) => ORDERS[page].includes(key) && !layout.hidden.includes(key))
          .map((key) => (
            <section
              className={'widget widget-' + key + (preview && selectedSection === key ? ' studio-section-selected' : '')}
              key={key}
              aria-label={layout.titles[key] || TITLES[key]}
              data-studio-section={preview ? key : undefined}
              data-section-width={sectionAppearance?.[key]?.width || 'stretch'}
              data-section-height={sectionAppearance?.[key]?.height || 'auto'}
              data-section-spacing={sectionAppearance?.[key]?.spacing || 'comfortable'}
              data-section-background={sectionAppearance?.[key]?.background || 'default'}
              data-section-dark={isDarkBackground(sectionAppearance?.[key]?.background)}
              data-legend={sectionAppearance?.[key]?.showLegend ?? presentation?.legend ?? true}
              style={{
                '--section-radius': `${sectionAppearance?.[key]?.corners ?? presentation?.corners ?? 0}px`,
                '--chart-accent': sectionAppearance?.[key]?.chartColor ?? (isDarkBackground(sectionAppearance?.[key]?.background) ? '#bfdbfe' : presentation?.color ?? '#0f172a'),
                backgroundColor: sectionAppearance?.[key]?.background?.startsWith('#') ? sectionAppearance?.[key]?.background : undefined,
              } as CSSProperties}
            >
              <div className="widget-heading">
                  <div>
                    <span className="widget-eyebrow">
                      {key === 'allocation'
                        ? 'ALLOCATION'
                        : key === 'growth'
                          ? 'PERFORMANCE'
                          : page === 'portfolio'
                            ? 'COMPONENTS'
                            : page === 'risk'
                              ? 'PORTFOLIO ANALYTICS'
                              : page === 'signals'
                                ? 'SIGNALS'
                                : page === 'factors'
                                  ? 'FACTORS'
                                  : 'BACKTEST'}
                    </span>
                    <h3>{layout.titles[key] || TITLES[key]}</h3>
                  </div>
                  <span className="widget-dot">···</span>
              </div>
              {widgets[key]}
            </section>
          ))}
      </div>
      {sectionOrder.every((key) => layout.hidden.includes(key)) && (
        <div className="empty-chart">
          <p>All sections are hidden. Open Studio and choose Add sections to show them again.</p>
        </div>
      )}
    </div>
  );
}
export function ChangeIndicator({ value }: { value: number | null }) {
  return (
    <span className={(value ?? 0) >= 0 ? 'positive' : 'negative'}>
      {(value ?? 0) >= 0 ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}{' '}
      {percent(value)}
    </span>
  );
}
