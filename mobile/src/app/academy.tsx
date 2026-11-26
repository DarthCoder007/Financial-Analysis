import { router } from 'expo-router';
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { Animated, Easing, Platform, Pressable, ScrollView, type ScrollViewInstance, StyleSheet, View } from 'react-native';

import { Icon } from '@/components/Icon';
import { PressScale } from '@/components/PressScale';
import { Screen } from '@/components/Screen';
import { AppText, Chip, IconButton } from '@/components/ui';
import { academyDisclaimer, type Lesson, type Quiz, tracks } from '@/content/academy';
import { tx } from '@/i18n';
import { useReducedMotion } from '@/lib/motion';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const NATIVE = Platform.OS !== 'web';

function back() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

/** Fades and slides its content in when it first appears; still with "reduce motion". */
function Appear({ children, delay = 0 }: { children: ReactNode; delay?: number }) {
  const reduced = useReducedMotion();
  const [progress] = useState(() => new Animated.Value(0));
  useEffect(() => {
    if (reduced) {
      progress.setValue(1);
      return;
    }
    Animated.timing(progress, { toValue: 1, duration: 260, delay, easing: Easing.out(Easing.cubic), useNativeDriver: NATIVE }).start();
  }, [progress, reduced, delay]);
  const translateY = progress.interpolate({ inputRange: [0, 1], outputRange: [8, 0] });
  return <Animated.View style={{ opacity: progress, transform: [{ translateY }] }}>{children}</Animated.View>;
}

function LessonCard({ lesson, open, onToggle, index }: { lesson: Lesson; open: boolean; onToggle: () => void; index: number }) {
  const t = useTheme();
  const reduced = useReducedMotion();
  const [turn] = useState(() => new Animated.Value(open ? 1 : 0));
  useEffect(() => {
    Animated.timing(turn, { toValue: open ? 1 : 0, duration: reduced ? 0 : 200, useNativeDriver: NATIVE }).start();
  }, [open, reduced, turn]);
  const rotate = turn.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '180deg'] });

  return (
    <View style={[styles.lesson, { backgroundColor: t.surface, borderColor: open ? t.accent : t.border, borderRadius: t.cardRadius }]}>
      <PressScale
        to={0.98}
        onPress={onToggle}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`${index + 1}. ${lesson.title}. ${lesson.summary}`}
        style={styles.lessonHead}>
        <View style={[styles.lessonNo, { backgroundColor: open ? t.accent : t.surfaceAlt }]}>
          <AppText variant="caption" numeric color={open ? t.onAccent : t.textSecondary} style={{ fontWeight: '700' }}>
            {index + 1}
          </AppText>
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <AppText variant="headline">{lesson.title}</AppText>
          <AppText variant="footnote" tone="muted">
            {lesson.summary}
          </AppText>
        </View>
        <Animated.View style={{ transform: [{ rotate }] }}>
          <Icon name="chevronDown" size={20} color={open ? t.accent : t.textMuted} />
        </Animated.View>
      </PressScale>
      {open ? (
        <Appear>
          <View style={styles.lessonBody}>
            {lesson.points.map((p) => (
              <View key={p.term} style={{ gap: 2 }}>
                <AppText variant="callout" style={{ fontWeight: '700' }}>
                  {p.term}
                </AppText>
                <AppText variant="footnote" tone="secondary">
                  {p.text}
                </AppText>
              </View>
            ))}
            {lesson.example ? (
              <View style={[styles.example, { backgroundColor: t.surfaceAlt, borderLeftColor: t.accent }]}>
                <AppText variant="caption" color={t.accent} style={{ fontWeight: '700' }}>
                  {lesson.example.title}
                </AppText>
                {lesson.example.lines.map((line) => (
                  <AppText key={line} variant="footnote" numeric>
                    {line}
                  </AppText>
                ))}
              </View>
            ) : null}
            {lesson.inApp ? (
              <View style={styles.inApp}>
                <Icon name="sparkle" size={16} color={t.accentAlt} />
                <AppText variant="footnote" tone="secondary" style={{ flex: 1 }}>
                  <AppText variant="footnote" style={{ fontWeight: '700' }}>
                    {tx('Esvex’te: ', 'In Esvex: ')}
                  </AppText>
                  {lesson.inApp}
                </AppText>
              </View>
            ) : null}
          </View>
        </Appear>
      ) : null}
    </View>
  );
}

/** One self-check question: the answer and why appear after a choice; no score is kept. */
function QuizCard({ quiz }: { quiz: Quiz }) {
  const t = useTheme();
  const [picked, setPicked] = useState<number | null>(null);
  const answered = picked !== null;
  const right = picked === quiz.answer;
  return (
    <View style={[styles.quiz, { backgroundColor: t.surface, borderColor: t.border, borderRadius: t.cardRadius }]}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
        <Icon name="info" size={18} color={t.accent} />
        <AppText variant="caption" color={t.accent} style={{ fontWeight: '700', letterSpacing: 0.4 }}>
          {tx('KENDİNİ DENE', 'TEST YOURSELF')}
        </AppText>
      </View>
      <AppText variant="headline">{quiz.question}</AppText>
      <View style={{ gap: space.sm }} accessibilityRole="radiogroup">
        {quiz.options.map((option, i) => {
          const isAnswer = i === quiz.answer;
          const chosen = picked === i;
          const tone = answered && isAnswer ? t.success : answered && chosen ? t.warn : t.border;
          return (
            <PressScale
              key={option}
              to={0.98}
              onPress={() => setPicked(i)}
              accessibilityRole="radio"
              accessibilityState={{ checked: chosen }}
              accessibilityLabel={`${option}${answered && isAnswer ? tx(', doğru cevap', ', correct answer') : ''}`}
              style={[
                styles.option,
                { borderColor: tone, backgroundColor: chosen ? t.surfaceAlt : 'transparent', borderRadius: Math.min(t.cardRadius, radius.md) },
              ]}>
              <View style={[styles.radio, { borderColor: chosen ? t.accent : t.neutral }]}>
                {chosen ? <View style={[styles.radioDot, { backgroundColor: t.accent }]} /> : null}
              </View>
              <AppText variant="footnote" style={{ flex: 1 }}>
                {option}
              </AppText>
              {answered && isAnswer ? <Icon name="check" size={18} strokeWidth={2.6} color={t.success} /> : null}
            </PressScale>
          );
        })}
      </View>
      {answered ? (
        <Appear>
          <View accessibilityLiveRegion="polite" style={{ gap: 2 }}>
            <AppText variant="callout" color={right ? t.success : t.warnText} style={{ fontWeight: '700' }}>
              {right ? tx('Doğru.', 'Correct.') : tx('Tam olarak değil.', 'Not quite.')}
            </AppText>
            <AppText variant="footnote" tone="secondary">
              {quiz.explanation}
            </AppText>
          </View>
        </Appear>
      ) : null}
    </View>
  );
}

/** "Eğitim": a short financial literacy guide in five tracks, opened from the market drawer. Fixed text, no model calls. */
export default function AcademyScreen() {
  const t = useTheme();
  const [trackId, setTrackId] = useState(tracks()[0]?.id ?? '');
  const [openId, setOpenId] = useState<string | null>(tracks()[0]?.lessons[0]?.id ?? null);
  const scroll = useRef<ScrollViewInstance>(null);
  const track = tracks().find((x) => x.id === trackId) ?? tracks()[0];
  if (!track) return null;

  const choose = (id: string) => {
    if (id === trackId) return;
    setTrackId(id);
    setOpenId(tracks().find((x) => x.id === id)?.lessons[0]?.id ?? null);
    scroll.current?.scrollTo({ y: 0, animated: true });
  };

  return (
    <Screen>
      <View style={styles.header}>
        <IconButton icon="back" label={tx('Geri', 'Back')} color={t.text} onPress={back} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <AppText variant="title" accessibilityRole="header" numberOfLines={1}>
            {tx('Eğitim', 'Academy')}
          </AppText>
          <AppText variant="caption" tone="muted" numberOfLines={1}>
            {tx('Finansal okuryazarlık rehberi', 'Financial literacy guide')}
          </AppText>
        </View>
      </View>
      <ScrollView ref={scroll} contentContainerStyle={styles.body}>
        <View style={styles.chips} accessibilityRole="tablist">
          {tracks().map((x) => (
            <Chip key={x.id} label={x.label} selected={x.id === track.id} onPress={() => choose(x.id)} />
          ))}
        </View>

        <Appear key={track.id}>
          <View style={{ gap: space.md }}>
            <View style={[styles.hero, { backgroundColor: t.accentSoft, borderColor: t.accent, borderRadius: t.cardRadius }]}>
              <View style={[styles.heroIcon, { backgroundColor: t.accent }]}>
                <Icon name={track.icon} size={22} color={t.onAccent} />
              </View>
              <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
                <AppText variant="headline">{track.title}</AppText>
                <AppText variant="footnote" tone="secondary">
                  {track.intro}
                </AppText>
                <AppText variant="caption" tone="muted" numeric>
                  {tx(`${track.lessons.length} kısa ders · 1 soru`, `${track.lessons.length} short lessons · 1 question`)}
                </AppText>
              </View>
            </View>
            {track.lessons.map((lesson, i) => (
              <LessonCard
                key={lesson.id}
                lesson={lesson}
                index={i}
                open={openId === lesson.id}
                onToggle={() => setOpenId((cur) => (cur === lesson.id ? null : lesson.id))}
              />
            ))}
            <QuizCard key={`${track.id}-quiz`} quiz={track.quiz} />
          </View>
        </Appear>

        <NextTrack current={track.id} onChoose={choose} />

        <View accessibilityRole="text" style={[styles.disclaimer, { backgroundColor: t.surfaceAlt }]}>
          <AppText variant="caption" style={{ fontWeight: '700' }}>
            {tx('Eğitim amaçlıdır', 'For education only')}
          </AppText>
          <AppText variant="caption" tone="secondary">
            {academyDisclaimer()}
          </AppText>
        </View>
      </ScrollView>
    </Screen>
  );
}

function NextTrack({ current, onChoose }: { current: string; onChoose: (id: string) => void }) {
  const t = useTheme();
  const at = tracks().findIndex((x) => x.id === current);
  const next = tracks()[at + 1];
  if (!next) return null;
  return (
    <Pressable
      onPress={() => onChoose(next.id)}
      accessibilityRole="button"
      accessibilityLabel={`${tx('Sonraki konu', 'Next topic')}: ${next.title}`}
      style={({ pressed }) => [styles.next, { borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <AppText variant="caption" tone="muted">
          {tx('Sonraki konu', 'Next topic')}
        </AppText>
        <AppText variant="callout" style={{ fontWeight: '600' }}>
          {next.title}
        </AppText>
      </View>
      <Icon name="chevronRight" size={18} color={t.accent} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', gap: space.xs, paddingLeft: space.xs, paddingRight: space.lg, minHeight: 60 },
  body: { paddingHorizontal: space.lg, paddingTop: space.xs, paddingBottom: space.xxxl, gap: space.lg },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  hero: { flexDirection: 'row', gap: space.md, padding: space.lg, borderWidth: StyleSheet.hairlineWidth },
  heroIcon: { width: 40, height: 40, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  lesson: { borderWidth: StyleSheet.hairlineWidth, overflow: 'hidden' },
  lessonHead: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.lg, minHeight: 64 },
  lessonNo: { width: 28, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
  lessonBody: { paddingHorizontal: space.lg, paddingBottom: space.lg, gap: space.md },
  example: { gap: 4, padding: space.md, borderLeftWidth: 3, borderRadius: radius.sm },
  inApp: { flexDirection: 'row', gap: space.sm, alignItems: 'flex-start' },
  quiz: { gap: space.md, padding: space.lg, borderWidth: StyleSheet.hairlineWidth },
  option: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48, paddingHorizontal: space.md, paddingVertical: space.sm, borderWidth: 1 },
  radio: { width: 18, height: 18, borderRadius: 9, borderWidth: 2, alignItems: 'center', justifyContent: 'center' },
  radioDot: { width: 8, height: 8, borderRadius: 4 },
  next: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: space.lg, borderWidth: 1, borderRadius: radius.lg, borderStyle: 'dashed' },
  disclaimer: { borderRadius: 14, padding: space.lg, gap: space.xs },
});
