import type * as React from 'react';

export type IconName = 'check' | 'cross' | 'question' | 'dash' | 'alert' | 'play' | 'pause' | 'phone' | 'arrow' | 'lock' | 'mic' | 'grid' | 'list' | 'user' | 'users' | 'report' | 'settings' | 'wave' | 'bolt' | 'flag' | 'plus' | 'chevron' | 'search' | 'share';
export type Outcome = 'pass' | 'fail' | 'inconclusive' | 'consistent' | 'contradicted' | 'unverified' | 'fix-verified' | 'still-failing' | 'new-failure' | 'no-answer' | 'couldnt-connect';
export type CallState = 'queued' | 'dialing' | 'in-call' | 'judging' | 'done' | 'no-answer' | 'couldnt-connect' | 'timed-out' | 'cancelled';

/** The lockup: mark plus live wordmark "heckle". */
export interface LogoProps { size?: number; tone?: 'paper' | 'night'; animate?: 'intro' | 'loop'; markOnly?: boolean; href?: string; className?: string }
/** The mark alone: an H of two channels joined by a waveform. Animations need GSAP. */
export interface LogoMarkProps { size?: number; tone?: 'paper' | 'night'; animate?: 'intro' | 'loop'; fixed?: boolean; label?: string; className?: string }
export interface IconProps { name: IconName; size?: number; strokeWidth?: number; title?: string; className?: string }

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> { variant?: 'primary' | 'secondary' | 'ghost' | 'inverse' | 'danger'; size?: 's' | 'm' | 'l'; icon?: IconName; iconRight?: IconName; arrow?: boolean; loading?: boolean }
export interface BadgeProps { tone?: 'neutral' | 'lime' | 'pass' | 'fail' | 'warn'; icon?: IconName; children?: React.ReactNode; className?: string }
export interface VerdictProps { outcome: Outcome; size?: 'm' | 'l'; animate?: boolean; delay?: number; children?: React.ReactNode; className?: string }
export interface SeverityProps { level: 'critical' | 'high' | 'medium' | 'low' }
export interface LiveStatusProps { state: CallState; children?: React.ReactNode }

export interface EyebrowProps { index?: string; children?: React.ReactNode; className?: string }
export interface FrameProps { tone?: 'paper' | 'night'; stipple?: boolean; ticks?: boolean; bare?: boolean; label?: string; labelIndex?: string; style?: React.CSSProperties; className?: string; children?: React.ReactNode }
export interface NumberedCardProps { index?: string; eyebrow?: string; icon?: IconName; title: React.ReactNode; meta?: React.ReactNode; flat?: boolean; className?: string; children?: React.ReactNode }
export interface StatTileProps { label: string; value: number | string; unit?: string; decimals?: number; delta?: React.ReactNode; deltaTone?: 'pass' | 'fail'; tone?: 'paper' | 'lime'; countUp?: boolean; delay?: number; index?: string; className?: string }
export interface TabItem { id: string; label: string; icon?: IconName; count?: number }
export interface TabsProps { items: TabItem[]; value?: string; defaultValue?: string; onChange?: (id: string) => void; label?: string; className?: string }
export interface FieldProps extends React.InputHTMLAttributes<HTMLInputElement> { label?: string; hint?: string; error?: string; mono?: boolean }

export interface TopNavProps { links?: string[]; cta?: string; animateLogo?: boolean; className?: string }
export interface NavItem { id: string; label: string; icon: IconName; count?: number }
export interface SideNavProps { groups?: { label: string; items: NavItem[] }[]; active?: string; workspace?: string; className?: string }

export interface HighlightProps { tone?: 'fail' | 'lime'; sweep?: boolean; delay?: number; children?: React.ReactNode }
export interface TranscriptTurnProps { speaker: 'agent' | 'heckler'; name?: string; time: string; flagged?: boolean; note?: string; noteKind?: 'finding' | 'truth'; className?: string; children?: React.ReactNode }
export interface EvidenceRow { time: string; who: string; text: string }
export interface ReceiptProps { index?: string; eyebrow?: string; outcome: Outcome; severity?: SeverityProps['level']; claim: React.ReactNode; speaker?: string; time?: string; reason?: React.ReactNode; evidence?: EvidenceRow[]; audio?: WaveformProps; actions?: React.ReactNode; animate?: boolean; className?: string }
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

