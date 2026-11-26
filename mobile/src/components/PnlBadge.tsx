
import { router } from "expo-router";
import { StyleSheet } from "react-native";

import { usePortfolio } from "@/api/hooks";
import { tx } from "@/i18n";
import { setHomeSection } from "@/lib/homeSection";
import { pct } from "@/lib/format";
import { directionColors, signDirection } from "@/lib/labels";
import { headlineTotal } from "@/lib/pnl";
import { useSettings, useTheme } from "@/theme/settings";
import { radius, space } from "@/theme/tokens";

import { Icon } from "./Icon";
import { PressScale } from "./PressScale";
import { AppText } from "./ui";

/** Compact profit/loss of the whole portfolio for a header; opens the portfolio. Hidden without positions. */
export function PnlBadge() {
  const t = useTheme();
  const { balance } = useSettings();
  const { data } = usePortfolio();
  const total = data?.positions.length
    ? headlineTotal(data, balance)
    : undefined;
  if (!total || total.pnl_ratio === null) return null;
  const direction = signDirection(total.pnl_ratio);
  const [, color, background] = directionColors(t, direction);
  const text = pct(total.pnl_ratio, 1);
  return (
    <PressScale
      to={0.94}
      onPress={() => {
        setHomeSection("portfolio");
        router.navigate("/");
      }}
      accessibilityRole="button"
      accessibilityLabel={tx(`Portföy kâr zarar ${text}. Portföyü aç`, `Portfolio profit and loss ${text}. Open portfolio`)}
      hitSlop={6}
      style={({ pressed }) => [
        styles.badge,
        { backgroundColor: background, opacity: pressed ? 0.7 : 1 },
      ]}
    >
      <Icon
        name={
          direction === "bearish"
            ? "trendDown"
            : direction === "bullish"
              ? "trendUp"
              : "flat"
        }
        size={14}
        color={color}
      />
      <AppText
        variant="footnote"
        numeric
        color={color}
        style={{ fontWeight: "700" }}
        numberOfLines={1}
      >
        {text}
      </AppText>
    </PressScale>
  );
}

const styles = StyleSheet.create({
  badge: {
    minHeight: 32,
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: space.sm + 2,
    borderRadius: radius.pill,
    marginVertical: 6,
  },
});
