import React from 'react';
import { Badge, BadgeVariant } from '../common/Badge';
import { DispatchStatus } from '../../types/outward';

interface DispatchStatusBadgeProps {
  status: DispatchStatus;
  size?: 'sm' | 'md';
}

export const DispatchStatusBadge: React.FC<DispatchStatusBadgeProps> = ({
  status,
  size = 'md',
}) => {
  const config: Record<DispatchStatus, { label: string; variant: BadgeVariant }> = {
    DRAFT: { label: 'Draft', variant: 'warning' },
    PICKING: { label: 'Picking in Progress', variant: 'info' },
    PICKED: { label: 'Picked & Staged', variant: 'accent' },
    DISPATCHED: { label: 'Dispatched', variant: 'success' },
    PARTIALLY_RETURNED: { label: 'Partially Returned', variant: 'warning' },
    RETURNED_TO_STOCK: { label: 'Returned to Stock', variant: 'neutral' },
    CANCELLED: { label: 'Cancelled', variant: 'neutral' },
  };

  const current = config[status] || { label: status, variant: 'neutral' };

  return (
    <Badge variant={current.variant} size={size} dot>
      {current.label}
    </Badge>
  );
};
