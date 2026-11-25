import { AuthPortal } from '@/components/AuthPortal';

/** First screen until the user signs in or chooses to go on as a guest (see _layout.tsx). */
export default function WelcomeScreen() {
  return <AuthPortal />;
}
