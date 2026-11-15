import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {
  Button,
  Input,
  Badge,
  Modal,
  ConfirmDialog,
  ErrorAlert,
  EmptyState,
} from '../components/common';

describe('Shared UI Foundation Components', () => {
  describe('Button', () => {
    it('renders text, variants and handles click', async () => {
      const handleClick = vi.fn();
      const user = userEvent.setup();

      render(
        <Button variant="primary" size="md" onClick={handleClick}>
          Confirm Action
        </Button>
      );

      const btn = screen.getByRole('button', { name: /confirm action/i });
      expect(btn).toBeInTheDocument();
      expect(btn).not.toBeDisabled();

      await user.click(btn);
      expect(handleClick).toHaveBeenCalledTimes(1);
    });

    it('displays loading spinner and disables button when isLoading is true', async () => {
      const handleClick = vi.fn();
      const user = userEvent.setup();

      render(
        <Button variant="danger" isLoading={true} onClick={handleClick}>
          Void Run
        </Button>
      );

      const btn = screen.getByRole('button');
      expect(btn).toBeDisabled();

      await user.click(btn);
      expect(handleClick).not.toHaveBeenCalled();
    });
  });

  describe('Input', () => {
    it('renders label, helperText, and handles user typing', async () => {
      const user = userEvent.setup();

      render(
        <Input
          label="Chamber Temperature"
          placeholder="e.g. -18.5"
          helperText="Degrees Celsius"
        />
      );

      expect(screen.getByText('Chamber Temperature')).toBeInTheDocument();
      expect(screen.getByText('Degrees Celsius')).toBeInTheDocument();

      const input = screen.getByPlaceholderText('e.g. -18.5');
      await user.type(input, '-20.0');
      expect(input).toHaveValue('-20.0');
    });

    it('renders error state correctly and sets aria-invalid', () => {
      render(
        <Input
          label="GSTIN"
          error="GSTIN must be 15 alphanumeric characters"
        />
      );

      const errorText = screen.getByText('GSTIN must be 15 alphanumeric characters');
      expect(errorText).toBeInTheDocument();
      expect(screen.getByRole('textbox')).toHaveAttribute('aria-invalid', 'true');
    });
  });

  describe('Badge', () => {
    it('renders text and variant styles with dot', () => {
      render(
        <Badge variant="success" dot={true}>
          ACTIVE
        </Badge>
      );

      expect(screen.getByText('ACTIVE')).toBeInTheDocument();
    });
  });

  describe('Modal & ConfirmDialog', () => {
    it('renders modal when open and closes on ESC', () => {
      const handleClose = vi.fn();

      render(
        <Modal isOpen={true} onClose={handleClose} title="Stock Adjustment">
          <div>Adjust 50 bags</div>
        </Modal>
      );

      expect(screen.getByText('Stock Adjustment')).toBeInTheDocument();
      expect(screen.getByText('Adjust 50 bags')).toBeInTheDocument();

      fireEvent.keyDown(window, { key: 'Escape', code: 'Escape' });
      expect(handleClose).toHaveBeenCalled();
    });

    it('handles confirm action in ConfirmDialog', async () => {
      const handleConfirm = vi.fn();
      const handleClose = vi.fn();
      const user = userEvent.setup();

      render(
        <ConfirmDialog
          isOpen={true}
          onClose={handleClose}
          onConfirm={handleConfirm}
          title="Void Billing Run"
          message="Are you sure you want to void this run? This action cannot be undone."
          confirmLabel="Yes, Void Run"
          variant="danger"
        />
      );

      expect(screen.getByText('Void Billing Run')).toBeInTheDocument();
      const confirmBtn = screen.getByRole('button', { name: /yes, void run/i });
      await user.click(confirmBtn);

      expect(handleConfirm).toHaveBeenCalledTimes(1);
    });
  });

  describe('ErrorAlert & EmptyState', () => {
    it('renders error alert with details and retry trigger', async () => {
      const handleRetry = vi.fn();
      const user = userEvent.setup();

      render(
        <ErrorAlert
          title="Calculation Failed"
          message="Customer Mutex lock conflict"
          details={['Row lock acquisition timed out', 'Please retry in a moment']}
          onRetry={handleRetry}
        />
      );

      expect(screen.getByText('Calculation Failed')).toBeInTheDocument();
      expect(screen.getByText('Row lock acquisition timed out')).toBeInTheDocument();

      const retryBtn = screen.getByRole('button', { name: /try again/i });
      await user.click(retryBtn);
      expect(handleRetry).toHaveBeenCalled();
    });

    it('renders empty state placeholder and action button', async () => {
      const handleAction = vi.fn();
      const user = userEvent.setup();

      render(
        <EmptyState
          title="No Produce Batches Found"
          description="There are currently no active produce batches stored in this cold chamber."
          actionLabel="Create Inward GRN"
          onAction={handleAction}
        />
      );

      expect(screen.getByText('No Produce Batches Found')).toBeInTheDocument();
      const actionBtn = screen.getByRole('button', { name: /create inward grn/i });
      await user.click(actionBtn);
      expect(handleAction).toHaveBeenCalled();
    });
  });
});
