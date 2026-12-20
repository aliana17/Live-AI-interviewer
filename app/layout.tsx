import './globals.css';
import type { Metadata } from 'next';

export const metadata: Metadata = { title: 'Interview Coach', description: 'A thoughtful space to practice your next interview.' };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
