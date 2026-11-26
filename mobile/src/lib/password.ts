import { tx } from '@/i18n';

/**
 * Password rules, shown while typing. The server decides (backend/app/domain/passwords.py): keep the two in step.
 * A letter is a character with case, so that both languages understand the same (Ş, İ and ı included).
 */
export type PasswordRule = 'min_length' | 'uppercase' | 'lowercase' | 'digit' | 'special';

export const PASSWORD_MAX = 128;
const PASSWORD_MIN = 8;

const isLetter = (c: string) => c.toLowerCase() !== c.toUpperCase();
const isDigit = (c: string) => c >= '0' && c <= '9';
const isPrintable = (c: string) => !/[\s\u0000-\u001f\u007f-\u009f]/.test(c);

type Rule = { rule: PasswordRule; label: () => string; met: (chars: string[]) => boolean };

const RULES: readonly Rule[] = [
  { rule: 'min_length', label: () => tx('En az 8 karakter', 'At least 8 characters'), met: (chars) => chars.length >= PASSWORD_MIN },
  { rule: 'uppercase', label: () => tx('Büyük harf', 'Uppercase letter'), met: (chars) => chars.some((c) => c !== c.toLowerCase()) },
  { rule: 'lowercase', label: () => tx('Küçük harf', 'Lowercase letter'), met: (chars) => chars.some((c) => c !== c.toUpperCase()) },
  { rule: 'digit', label: () => tx('Rakam', 'Digit'), met: (chars) => chars.some(isDigit) },
  { rule: 'special', label: () => tx('Özel karakter', 'Special character'), met: (chars) => chars.some((c) => !isLetter(c) && !isDigit(c) && isPrintable(c)) },
];

export type PasswordCheck = { rule: PasswordRule; label: string; met: boolean };

export function checkPassword(password: string): PasswordCheck[] {
  const chars = [...password.normalize('NFKC')];
  return RULES.map(({ rule, label, met }) => ({ rule, label: label(), met: met(chars) }));
}

/** Only catches slips; the server validates the address. */
export function looksLikeEmail(text: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(text.trim());
}
