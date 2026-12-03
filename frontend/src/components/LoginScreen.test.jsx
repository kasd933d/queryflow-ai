import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import LoginScreen from './LoginScreen.jsx';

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
});
