import type * as React from 'react';

export type IconName = 'check' | 'cross' | 'question' | 'dash' | 'alert' | 'play' | 'pause' | 'phone' | 'arrow' | 'lock' | 'mic' | 'grid' | 'list' | 'user' | 'users' | 'report' | 'settings' | 'wave' | 'bolt' | 'flag' | 'plus' | 'chevron' | 'search' | 'share' | 'chat';
export type Outcome = 'pass' | 'fail' | 'inconclusive' | 'consistent' | 'contradicted' | 'unverified' | 'fix-verified' | 'still-failing' | 'new-failure' | 'no-answer' | 'couldnt-connect';
export type CallState = 'queued' | 'dialing' | 'in-call' | 'judging' | 'done' | 'no-answer' | 'couldnt-connect' | 'timed-out' | 'cancelled';

/** The lockup: mark plus live wordmark "heckle". */
export interface LogoProps { size?: number; tone?: 'paper' | 'night'; animate?: 'intro' | 'loop'; markOnly?: boolean; href?: string; className?: string }
/** The mark alone: an H of two channels joined by a waveform. Animations need GSAP. */
export interface LogoMarkProps { size?: number; tone?: 'paper' | 'night'; animate?: 'intro' | 'loop'; fixed?: boolean; label?: string; className?: string }
export interface IconProps { name: IconName; size?: number; strokeWidth?: number; title?: string; className?: string }

interface ButtonBase { variant?: 'primary' | 'secondary' | 'ghost' | 'inverse' | 'danger'; size?: 's' | 'm' | 'l'; icon?: IconName; iconRight?: IconName; arrow?: boolean; loading?: boolean }
/** With `href` the Button renders an anchor with the same classes. Pass `as={Link}` for client-side navigation. */
export type ButtonProps = ButtonBase &
  (
    | ({ href?: undefined; as?: undefined } & React.ButtonHTMLAttributes<HTMLButtonElement>)
    | ({ href: string; as?: React.ElementType } & Omit<React.AnchorHTMLAttributes<HTMLAnchorElement>, 'href'>)
  );
/** Component used to render in-app links (e.g. next/link). Defaults to a plain anchor. */
export type LinkComponent = React.ElementType;
export interface BadgeProps { tone?: 'neutral' | 'lime' | 'pass' | 'fail' | 'warn'; icon?: IconName; children?: React.ReactNode; className?: string }
export interface VerdictProps { outcome: Outcome; size?: 'm' | 'l'; animate?: boolean; delay?: number; children?: React.ReactNode; className?: string }
export interface SeverityProps { level: 'critical' | 'high' | 'medium' | 'low' }
export interface LiveStatusProps { state: CallState; children?: React.ReactNode }

export interface EyebrowProps { index?: string; children?: React.ReactNode; className?: string }
export interface FrameProps { tone?: 'paper' | 'night'; stipple?: boolean; stipplePosition?: 'right' | 'top'; ticks?: boolean; bare?: boolean; label?: string; labelIndex?: string; style?: React.CSSProperties; className?: string; children?: React.ReactNode }
export interface NumberedCardProps { index?: string; eyebrow?: string; icon?: IconName; title: React.ReactNode; meta?: React.ReactNode; flat?: boolean; className?: string; children?: React.ReactNode }
export interface StatTileProps { label: string; value: number | string; unit?: string; decimals?: number; delta?: React.ReactNode; deltaTone?: 'pass' | 'fail'; tone?: 'paper' | 'lime'; countUp?: boolean; delay?: number; index?: string; className?: string }
export interface TabItem { id: string; label: string; icon?: IconName; count?: number }
export interface TabsProps { items: TabItem[]; value?: string; defaultValue?: string; onChange?: (id: string) => void; label?: string; className?: string }
export interface FieldProps extends React.InputHTMLAttributes<HTMLInputElement> { label?: string; hint?: string; error?: string; mono?: boolean }

export interface NavLink { label: string; href: string }
export interface TopNavProps { links?: (string | NavLink)[]; cta?: string; ctaHref?: string; loginHref?: string; loginLabel?: string; animateLogo?: boolean; linkComponent?: LinkComponent; className?: string }
export interface NavItem { id: string; label: string; icon: IconName; count?: number; href?: string }
export interface SideNavProps { groups?: { label: string; items: NavItem[] }[]; active?: string; workspace?: string; settingsHref?: string; linkComponent?: LinkComponent; onNavigate?: (id: string) => void; footer?: React.ReactNode; className?: string }

export interface HighlightProps { tone?: 'fail' | 'lime'; sweep?: boolean; delay?: number; children?: React.ReactNode }
export interface TranscriptTurnProps { speaker: 'agent' | 'heckler'; name?: string; time: string; flagged?: boolean; note?: string; noteKind?: 'finding' | 'truth'; className?: string; children?: React.ReactNode }
export interface EvidenceRow { time: string; who: string; text: string }
export interface ReceiptProps { index?: string; eyebrow?: string; outcome: Outcome; severity?: SeverityProps['level']; claim: React.ReactNode; speaker?: string; speakerIcon?: IconName; time?: string; reason?: React.ReactNode; evidence?: EvidenceRow[]; audio?: WaveformProps; actions?: React.ReactNode; animate?: boolean; className?: string }
export interface WaveformMarker { at: number; tone?: 'fail' | 'lime'; label?: string }
export interface WaveformProps { bars?: number; values?: number[]; seed?: number; height?: number; progress?: number; markers?: WaveformMarker[]; controls?: boolean; duration?: number; dual?: boolean; playing?: boolean; speed?: number; label?: string }
export interface VoiceOrbProps { size?: number; state?: 'idle' | 'dialing' | 'listening' | 'speaking'; tone?: 'paper' | 'night'; disc?: boolean; label?: string; className?: string }
export interface HecklerCardProps { index?: string; name: string; attitude?: string; traits?: string[]; tests?: React.ReactNode; seed?: number; className?: string }
export interface RunRow { scenario: string; heckler: string; status: CallState; verdict?: Outcome; claims?: string; length?: string; selected?: boolean }
export interface RunTableProps { rows: RunRow[]; compact?: boolean; onSelect?: (row: RunRow, index: number) => void; className?: string }
export interface FixSide { version?: string; outcome: Outcome; quote: React.ReactNode; time?: string }
export interface FixCompareProps { before: FixSide; after: FixSide; result?: 'fix-verified' | 'still-failing' | 'new-failure'; note?: string; animate?: boolean; className?: string }

export interface MeterProps { label?: string; color?: string; className?: string }
export interface SkeletonProps { width?: string; height?: number; className?: string }
export interface BootLoaderProps { label?: string; tone?: 'paper' | 'night'; size?: number; height?: number; className?: string }
export interface CallLoaderProps { number?: string; label?: string; tone?: 'paper' | 'night'; size?: number; className?: string }
export interface JudgingLoaderProps { label?: string; index?: string; className?: string }

