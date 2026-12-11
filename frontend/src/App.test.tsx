import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import App from './App';

describe('App', () => {
  it('renders the application title and empty state prompt', () => {
    render(<App />);

    expect(screen.getByText('訂閱管家')).toBeInTheDocument();
    expect(
      screen.getByText('這個月你還沒有任何訂閱紀錄。')
    ).toBeInTheDocument();
  });
});
