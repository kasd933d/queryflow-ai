import { useState } from 'react';
import { ArrowRight, Lock, UserPlus } from 'lucide-react';
import SceneCanvas from './SceneCanvas.jsx';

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
  return <p className="qf-field-error">{message}</p>;
}

function Fact({ term, children }) {
  return (
    <div className="qf-fact">
      <dt>{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}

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
    <div className="qf-login">
      <SceneCanvas />

      <div className="qf-login-inner">
        <header className="qf-login-top">
          <span className="qf-brand-mark" aria-hidden="true">
            Q
          </span>
          <div>
            <div className="qf-brand-name">
              QueryFlow<span>AI</span>
            </div>
            <div className="qf-brand-tag">Text to SQL · reviewed before it runs</div>
          </div>
          <span className="qf-eyebrow ml-auto hidden sm:inline">Read-only workspace</span>
        </header>

        <main className="qf-login-main">
          <section className="qf-login-copy">
            <p className="qf-eyebrow">A quiet interface for loud data</p>
            <h1 className="qf-login-title">
              Ask your database
              <br />a <em>question.</em>
            </h1>
            <p className="qf-login-lead">
              Plain English in, reviewed SQL and real rows out. Every query is guarded, and
              nothing is written until you confirm it yourself.
            </p>

            <dl className="qf-facts">
              <Fact term="Reads">
                Customers, products and orders, answered in one pass.
              </Fact>
              <Fact term="Writes">
                Previewed field by field, then confirmed — or cancelled.
              </Fact>
              <Fact term="Guardrail">
                SELECT only for visitors. Inserts stay with the workspace owner.
              </Fact>
            </dl>
          </section>

          <section className="qf-auth" aria-labelledby="auth-title">
            <div className="qf-auth-head">
              <div>
                <h2 id="auth-title" className="qf-auth-title">
                  {isRegister ? 'Create an account' : 'Welcome back'}
                </h2>
                <p className="qf-auth-sub">
                  {isRegister
                    ? 'Read-only access · email is optional.'
                    : 'Sign in to continue to the workspace.'}
                </p>
              </div>
              <span className="qf-chip">{isRegister ? 'New' : 'Secure'}</span>
            </div>

            <form onSubmit={submit} className="qf-auth-form" noValidate>
              <div>
                <label htmlFor="login-username" className="qf-label">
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
                  className="qf-input"
                />
                <FieldError message={fieldErrors.username} />
              </div>

              {isRegister && (
                <div>
                  <label htmlFor="register-email" className="qf-label">
                    Email
                  </label>
                  <input
                    id="register-email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    placeholder="Optional — never used to sign in"
                    value={email}
                    aria-invalid={Boolean(fieldErrors.email)}
                    onChange={(event) => setEmail(event.target.value)}
                    className="qf-input"
                  />
                  <FieldError message={fieldErrors.email} />
                </div>
              )}

              <div>
                <label htmlFor="login-password" className="qf-label">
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
                  className="qf-input"
                />
                {isRegister && !fieldErrors.password && (
                  <p className="qf-hint">At least {MIN_PASSWORD} characters.</p>
                )}
                <FieldError message={fieldErrors.password} />
              </div>

              {isRegister && (
                <div>
                  <label htmlFor="register-confirm" className="qf-label">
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
                    className="qf-input"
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
                <p role="alert" className="qf-alert">
                  {error}
                </p>
              )}

              <button type="submit" disabled={!canSubmit} className="qf-btn qf-btn--primary qf-btn--wide">
                {isRegister ? <UserPlus size={14} /> : <Lock size={14} />}
                {busy
                  ? isRegister
                    ? 'Creating account…'
                    : 'Signing in…'
                  : isRegister
                    ? 'Create account'
                    : 'Sign in'}
                {!busy && <ArrowRight size={14} className="ml-auto opacity-70" />}
              </button>
            </form>

            {onRegister && (
              <p className="qf-auth-foot">
                {isRegister ? 'Already have an account?' : 'New here?'}{' '}
                <button
                  type="button"
                  onClick={() => switchMode(isRegister ? 'login' : 'register')}
                  className="qf-link ml-1"
                >
                  {isRegister ? 'Sign in' : 'Create an account'}
                </button>
              </p>
            )}

            {!onRegister && (
              <p className="qf-auth-foot">
                Accounts are created by the operator with{' '}
                <code className="qf-mono text-[11px]">scripts/create_user.py</code>.
              </p>
            )}
          </section>
        </main>

        <footer className="qf-login-foot">
          <span>QueryFlow AI</span>
          <span>Gemini · OpenAI · Groq</span>
          <span>Preview → confirm → insert</span>
        </footer>
      </div>
    </div>
  );
}
