import React from 'react';
import { Badge, BadgeVariant } from '../common/Badge';
import { BookingStatus } from '../../types/booking';

interface BookingStatusBadgeProps {
  status: BookingStatus;
  size?: 'sm' | 'md';
}

export const BookingStatusBadge: React.FC<BookingStatusBadgeProps> = ({
  status,
  size = 'md',
}) => {
  const config: Record<BookingStatus, { label: string; variant: BadgeVariant }> = {
    PENDING: { label: 'Pending', variant: 'warning' },
    CONFIRMED: { label: 'Confirmed', variant: 'info' },
    PARTIALLY_RECEIVED: { label: 'Partially Received', variant: 'accent' },
    COMPLETED: { label: 'Completed', variant: 'success' },
    CANCELLED: { label: 'Cancelled', variant: 'neutral' },
    EXPIRED: { label: 'Expired', variant: 'danger' },
  };

  const current = config[status] || { label: status, variant: 'neutral' };

  return (
    <Badge variant={current.variant} size={size} dot>
      {current.label}
    </Badge>
  );
};

