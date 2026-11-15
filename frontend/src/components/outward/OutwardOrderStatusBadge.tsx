import React from 'react';
import { Badge, BadgeVariant } from '../common/Badge';
import { OutwardOrderStatus } from '../../types/outward';

interface OutwardOrderStatusBadgeProps {
  status: OutwardOrderStatus;
  size?: 'sm' | 'md';
}

export const OutwardOrderStatusBadge: React.FC<OutwardOrderStatusBadgeProps> = ({
  status,
  size = 'md',
}) => {
  const config: Record<OutwardOrderStatus, { label: string; variant: BadgeVariant }> = {
    DRAFT: { label: 'Draft', variant: 'warning' },
    CONFIRMED: { label: 'Confirmed', variant: 'info' },
    PARTIALLY_DISPATCHED: { label: 'Partially Dispatched', variant: 'accent' },
    COMPLETED: { label: 'Completed', variant: 'success' },
    CANCELLED: { label: 'Cancelled', variant: 'neutral' },
  };

  const current = config[status] || { label: status, variant: 'neutral' };

  return (
    <Badge variant={current.variant} size={size} dot>
      {current.label}
    </Badge>
  );
};
