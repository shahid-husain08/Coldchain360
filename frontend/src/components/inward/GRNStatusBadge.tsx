import React from 'react';
import { Badge, BadgeVariant } from '../common/Badge';
import { GoodsReceiptStatus } from '../../types/goodsReceipt';

interface GRNStatusBadgeProps {
  status: GoodsReceiptStatus;
  size?: 'sm' | 'md';
}

export const GRNStatusBadge: React.FC<GRNStatusBadgeProps> = ({
  status,
  size = 'md',
}) => {
  const config: Record<GoodsReceiptStatus, { label: string; variant: BadgeVariant }> = {
    DRAFT: { label: 'Draft', variant: 'warning' },
    APPROVED: { label: 'Approved', variant: 'success' },
    REJECTED: { label: 'Rejected', variant: 'danger' },
    CANCELLED: { label: 'Cancelled', variant: 'neutral' },
  };

  const current = config[status] || { label: status, variant: 'neutral' };

  return (
    <Badge variant={current.variant} size={size} dot>
      {current.label}
    </Badge>
  );
};

