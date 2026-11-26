import { View } from 'react-native';
import Svg, { Circle, Path } from 'react-native-svg';

export type IconName =
  | 'search'
  | 'close'
  | 'settings'
  | 'back'
  | 'chevronDown'
  | 'star'
  | 'starFilled'
  | 'plus'
  | 'check'
  | 'minus'
  | 'chart'
  | 'candles'
  | 'news'
  | 'external'
  | 'alert'
  | 'trendUp'
  | 'trendDown'
  | 'flat'
  | 'info'
  | 'radar'
  | 'bell'
  | 'user'
  | 'eye'
  | 'eyeOff'
  | 'menu'
  | 'chevronRight'
  | 'layers'
  | 'bolt'
  | 'exchange'
  | 'sparkle'
  | 'book';

const PATHS: Record<IconName, string[]> = {
  search: ['M20 20l-3.5-3.5'],
  close: ['M6 6l12 12M18 6L6 18'],
  settings: [
    'M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z',
    'M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  ],
  back: ['M15 5l-7 7 7 7'],
  chevronDown: ['M6 9l6 6 6-6'],
  star: ['M12 3.5l2.6 5.3 5.8.8-4.2 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z'],
  starFilled: ['M12 3.5l2.6 5.3 5.8.8-4.2 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z'],
  plus: ['M12 5v14M5 12h14'],
  check: ['M5 12l5 5L19 7'],
  minus: ['M8 12h8'],
  chart: ['M3 17l5-5 4 4 8-9', 'M15 7h5v5'],
  candles: ['M8 3v4M8 15v5M5 7h6v8H5z', 'M17 4v5M17 17v4M14 9h6v8h-6z'],
  news: ['M4 5h13v14H6a2 2 0 0 1-2-2z', 'M17 9h3v8a2 2 0 0 1-2 2', 'M8 9h5M8 13h5'],
  external: ['M14 4h6v6M20 4l-9 9', 'M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5'],
  alert: ['M12 3l10 18H2z', 'M12 10v4M12 17.5v.01'],
  trendUp: ['M7 17L17 7', 'M9 7h8v8'],
  trendDown: ['M7 7l10 10', 'M9 17h8V9'],
  flat: ['M5 12h14'],
  info: ['M12 11v6M12 7.5v.01'],
  bell: ['M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z', 'M10 20.5a2.2 2.2 0 0 0 4 0'],
  user: ['M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', 'M4.5 20.5a7.5 7.5 0 0 1 15 0'],
  eye: ['M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z', 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z'],
  eyeOff: ['M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z', 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z', 'M4 20L20 4'],
  menu: ['M4 7h16M4 12h16M4 17h16'],
  chevronRight: ['M9 5l7 7-7 7'],
  layers: ['M12 3l9 5-9 5-9-5z', 'M3 13l9 5 9-5'],
  bolt: ['M13 3L5 14h6l-1 7 8-11h-6z'],
  sparkle: ['M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z', 'M19 15.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z'],
  exchange: ['M4 8h15M15 4l4 4-4 4', 'M20 16H5M9 12l-4 4 4 4'],
  book: ['M12 6.5C10 5 7 4.5 4 5v13c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5V5c-3-.5-6 0-8 1.5z', 'M12 6.5V19'],
  radar: ['M12 12l6.4-6.4', 'M16.2 14.6a5 5 0 1 1-2.6-7.3', 'M12 12v.01'],
};

type Props = { name: IconName; size?: number; color: string; strokeWidth?: number };

export function Icon({ name, size = 22, color, strokeWidth = 2 }: Props) {
  const filled = name === 'starFilled';
  return (
    <View aria-hidden style={{ width: size, height: size }}>
    <Svg width={size} height={size} viewBox="0 0 24 24">
      {name === 'search' && <Circle cx={11} cy={11} r={7} stroke={color} strokeWidth={strokeWidth} fill="none" />}
      {(name === 'minus' || name === 'info' || name === 'radar') && (
        <Circle cx={12} cy={12} r={9} stroke={color} strokeWidth={strokeWidth} fill="none" />
      )}
      {PATHS[name].map((d) => (
        <Path
          key={d}
          d={d}
          stroke={color}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeLinejoin="round"
          fill={filled ? color : 'none'}
        />
      ))}
    </Svg>
    </View>
  );
}
