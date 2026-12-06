import { useState } from 'react';
import { Lock, Sparkles, UserPlus } from 'lucide-react';

const USERNAME_RE = /^[A-Za-z0-9_]{3,30}$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/;
const MIN_PASSWORD = 10;

/** Client-side checks that mirror the API, so mistakes are caught before a request. */
export function validateRegistration({ username, email, password, confirm }) {
  const fields = {};
  if (!USERNAME_RE.test(username.trim())) {
    fields.username = 'Use 3-30 characters: letters, digits and underscores.';
  }
  if (email.trim() && !EMAIL_RE.test(email.trim())) {
    fields.email = 'Enter a valid email address, for example name@example.com.';
  }
  if (password.length < MIN_PASSWORD) {
    fields.password = `Use at least ${MIN_PASSWORD} characters.`;
  }
  if (confirm !== password) {
    fields.confirm_password = 'The passwords do not match.';
  }
  return fields;
}

function FieldError({ message }) {
  if (!message) return null;
  return <p className="mt-1 text-[11px] text-rose-600 dark:text-rose-400">{message}</p>;
}

const inputClass =
  'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100';

export default function LoginScreen({ onLogin, onRegister }) {
  const [mode, setMode] = useState('login');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [website, setWebsite] = useState('');
  const [error, setError] = useState(null);
  const [fieldErrors, setFieldErrors] = useState({});
  const [busy, setBusy] = useState(false);

  const isRegister = mode === 'register';
  const canSubmit =
    username.trim().length > 0 &&
    password.length > 0 &&
    (!isRegister || confirm.length > 0) &&
    !busy;

  function switchMode(next) {
    setMode(next);
    setError(null);
    setFieldErrors({});
    setPassword('');
    setConfirm('');
  }

  async function submit(event) {
    event.preventDefault();
    if (!canSubmit) return;

    if (isRegister) {
      const problems = validateRegistration({ username, email, password, confirm });
      if (Object.keys(problems).length > 0) {
        setFieldErrors(problems);
        setError('Please correct the highlighted fields.');
        return;
      }
      if (website.trim()) return; // honeypot: never submitted by a browser
    }

    setBusy(true);
    setError(null);
    setFieldErrors({});
    try {
      if (isRegister) {
        await onRegister({ username: username.trim(), password, email: email.trim() });
      } else {
        await onLogin(username.trim(), password);
      }
    } catch (failure) {
      setFieldErrors(failure.fields || {});
      setError(failure.message || 'Could not sign in.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 dark:bg-slate-950">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-6 flex items-center gap-2">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Sparkles size={18} />
          </span>
          <div className="leading-tight">
            <h1 className="text-base font-semibold text-slate-900 dark:text-white">QueryFlow AI</h1>
            <p className="text-xs text-slate-500">
              {isRegister ? 'Create an account · read-only demo' : 'Ask in English · read-only by design'}
            </p>
          </div>
        </div>

        <form onSubmit={submit} className="space-y-3" noValidate>
          <div>
            <label
              htmlFor="login-username"
              className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300"
            >
              Username
            </label>
            <input
              id="login-username"
              name="username"
              autoComplete="username"
              autoFocus
              value={username}
              aria-invalid={Boolean(fieldErrors.username)}
              onChange={(event) => setUsername(event.target.value)}
              className={inputClass}
            />
            <FieldError message={fieldErrors.username} />
          </div>

          {isRegister && (
            <div>
              <label
                htmlFor="register-email"
                className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300"
              >
                Email <span className="font-normal text-slate-400">(optional)</span>
              </label>
              <input
                id="register-email"
                name="email"
                type="email"
                autoComplete="email"
                value={email}
                aria-invalid={Boolean(fieldErrors.email)}
                onChange={(event) => setEmail(event.target.value)}
                className={inputClass}
              />
              <FieldError message={fieldErrors.email} />
            </div>
          )}

          <div>
            <label
              htmlFor="login-password"
              className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300"
            >
              Password
            </label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              value={password}
              aria-invalid={Boolean(fieldErrors.password)}
              onChange={(event) => setPassword(event.target.value)}
              className={inputClass}
            />
            {isRegister && !fieldErrors.password && (
              <p className="mt-1 text-[11px] text-slate-400">At least {MIN_PASSWORD} characters.</p>
            )}
            <FieldError message={fieldErrors.password} />
          </div>

          {isRegister && (
            <div>
              <label
                htmlFor="register-confirm"
                className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300"
              >
                Confirm password
              </label>
              <input
                id="register-confirm"
                name="confirm_password"
                type="password"
                autoComplete="new-password"
                value={confirm}
                aria-invalid={Boolean(fieldErrors.confirm_password)}
                onChange={(event) => setConfirm(event.target.value)}
                className={inputClass}
              />
              <FieldError message={fieldErrors.confirm_password} />
            </div>
          )}

          {isRegister && (
            // Honeypot: hidden from people and screen readers, tempting to bots.
            <div className="hidden" aria-hidden="true">
              <label htmlFor="register-website">Website</label>
              <input
                id="register-website"
                name="website"
                tabIndex={-1}
                autoComplete="off"
                value={website}
                onChange={(event) => setWebsite(event.target.value)}
              />
            </div>
          )}

          {error && (
            <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={!canSubmit}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isRegister ? <UserPlus size={14} /> : <Lock size={14} />}
            {busy
              ? isRegister
                ? 'Creating account…'
                : 'Signing in…'
              : isRegister
                ? 'Create account'
                : 'Sign in'}
          </button>
        </form>

        {onRegister && (
          <p className="mt-4 text-center text-xs text-slate-500">
            {isRegister ? 'Already have an account?' : 'New here?'}{' '}
            <button
              type="button"
              onClick={() => switchMode(isRegister ? 'login' : 'register')}
              className="font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-400"
            >
              {isRegister ? 'Sign in' : 'Create an account'}
            </button>
          </p>
        )}

        {!onRegister && (
          <p className="mt-4 text-[11px] text-slate-500">
            Accounts are created by the operator with{' '}
            <code className="rounded bg-slate-100 px-1 py-0.5 dark:bg-slate-800">scripts/create_user.py</code>.
          </p>
        )}
      </div>
    </div>
  );
}
