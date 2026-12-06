import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import LoginScreen from './LoginScreen.jsx';

function openRegister(handlers = {}) {
  const onLogin = handlers.onLogin || vi.fn();
  const onRegister = handlers.onRegister || vi.fn().mockResolvedValue({ id: 4, username: 'new_user' });
  const view = render(<LoginScreen onLogin={onLogin} onRegister={onRegister} />);
  fireEvent.click(screen.getByRole('button', { name: /create an account/i }));
  return { ...view, onLogin, onRegister };
}

function fillRegistration({ username = 'new_user', password = 'correct horse 42', confirm } = {}) {
  fireEvent.change(screen.getByLabelText('Username'), { target: { value: username } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } });
  fireEvent.change(screen.getByLabelText('Confirm password'), {
    target: { value: confirm === undefined ? password : confirm },
  });
}

function serverError(message, extra = {}) {
  const failure = new Error(message);
  Object.assign(failure, extra);
  return failure;
}

describe('LoginScreen', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('submits the typed credentials and disables itself while signing in', async () => {
    let resolveLogin;
    const onLogin = vi.fn(
      () => new Promise((resolve) => { resolveLogin = resolve; }),
    );
    render(<LoginScreen onLogin={onLogin} />);

    fireEvent.change(screen.getByLabelText('Username'), { target: { value: ' sara ' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'hunter22' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    expect(onLogin).toHaveBeenCalledWith('sara', 'hunter22');
    expect(screen.getByRole('button', { name: /signing in/i })).toBeDisabled();

    resolveLogin({ id: 3, username: 'sara' });
    await waitFor(() => expect(screen.getByRole('button', { name: /sign in/i })).toBeEnabled());
  });

  it('keeps submit disabled until both fields are filled', () => {
    render(<LoginScreen onLogin={vi.fn()} />);

    expect(screen.getByRole('button', { name: /sign in/i })).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'sara' } });
    expect(screen.getByRole('button', { name: /sign in/i })).toBeDisabled();
  });

  it('shows the server error when sign-in fails', async () => {
    const onLogin = vi.fn().mockRejectedValue(new Error('Incorrect username or password.'));
    render(<LoginScreen onLogin={onLogin} />);

    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'sara' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect username or password.');
    expect(screen.getByRole('button', { name: /sign in/i })).toBeEnabled();
  });

  describe('sign up', () => {
    it('creates an account and returns to the signed-in app', async () => {
      const { onRegister } = openRegister();
      fillRegistration({ username: 'new_user', password: 'correct horse 42' });
      fireEvent.click(screen.getByRole('button', { name: /create account/i }));

      await waitFor(() => expect(onRegister).toHaveBeenCalledTimes(1));
      expect(onRegister).toHaveBeenCalledWith({
        username: 'new_user',
        password: 'correct horse 42',
        email: '',
      });
    });

    it('shows a duplicate-username conflict on the field', async () => {
      openRegister({
        onRegister: vi
          .fn()
          .mockRejectedValue(
            serverError('That username is already taken.', {
              fields: { username: 'That username is already taken.' },
            }),
          ),
      });
      fillRegistration();

      fireEvent.click(screen.getByRole('button', { name: /create account/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent('That username is already taken.');
      expect(screen.getByLabelText('Username')).toHaveAttribute('aria-invalid', 'true');
    });

    it('rejects a weak password before calling the API', async () => {
      const { onRegister } = openRegister();
      fillRegistration({ password: 'short', confirm: 'short' });

      fireEvent.click(screen.getByRole('button', { name: /create account/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent(/highlighted fields/i);
      expect(screen.getByText(/at least 10 characters/i)).toBeInTheDocument();
      expect(onRegister).not.toHaveBeenCalled();
    });

    it('refuses mismatched passwords without a request', async () => {
      const { onRegister } = openRegister();
      fillRegistration({ password: 'correct horse 42', confirm: 'correct horse 43' });

      fireEvent.click(screen.getByRole('button', { name: /create account/i }));

      expect(await screen.findByText(/passwords do not match/i)).toBeInTheDocument();
      expect(onRegister).not.toHaveBeenCalled();
    });

    it('explains the per-IP rate limit', async () => {
      openRegister({
        onRegister: vi
          .fn()
          .mockRejectedValue(serverError('Too many requests. Please wait a moment and try again.')),
      });
      fillRegistration();

      fireEvent.click(screen.getByRole('button', { name: /create account/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent(/too many requests/i);
    });

    it('shows the closed-for-now message when sign-up is disabled', async () => {
      openRegister({
        onRegister: vi
          .fn()
          .mockRejectedValue(
            serverError('New sign-ups are closed right now. Please try again later.'),
          ),
      });
      fillRegistration();

      fireEvent.click(screen.getByRole('button', { name: /create account/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent(/closed right now/i);
    });

    it('never submits the honeypot field', async () => {
      const { onRegister, container } = openRegister();
      fillRegistration();

      const honeypot = container.querySelector('input[name="website"]');
      expect(honeypot).not.toBeNull();
      fireEvent.change(honeypot, { target: { value: 'http://spam.example' } });
      fireEvent.click(screen.getByRole('button', { name: /create account/i }));

      await waitFor(() => expect(screen.getByRole('button', { name: /create account/i })).toBeEnabled());
      expect(onRegister).not.toHaveBeenCalled();
    });

    it('links back to sign in', () => {
      openRegister();

      fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));

      expect(screen.queryByLabelText('Confirm password')).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: /create an account/i })).toBeInTheDocument();
    });
  });
});
