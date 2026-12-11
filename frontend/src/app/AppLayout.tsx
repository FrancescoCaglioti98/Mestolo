import { Outlet } from 'react-router-dom';

/**
 * Minimal layout of the scaffold. The real shell (five sections, bottom bar on
 * phones, sidebar on computers, settings menu) arrives with T04.
 */
export function AppLayout() {
  return (
    <main className="mx-auto w-full max-w-3xl px-4 py-6">
      <Outlet />
    </main>
  );
}
