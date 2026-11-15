import React from 'react';
import { Badge, BadgeVariant } from '../common/Badge';
import { GatePassStatus } from '../../types/outward';

interface GatePassStatusBadgeProps {
  status: GatePassStatus;
  size?: 'sm' | 'md';
}

export const GatePassStatusBadge: React.FC<GatePassStatusBadgeProps> = ({
  status,
  size = 'md',
}) => {
  const config: Record<GatePassStatus, { label: string; variant: BadgeVariant }> = {
    ISSUED: { label: 'Issued (At Dock)', variant: 'warning' },
    DEPARTED: { label: 'Departed (Gate-Out)', variant: 'success' },
    CANCELLED_AT_GATE: { label: 'Cancelled at Gate', variant: 'neutral' },
  };

  const current = config[status] || { label: status, variant: 'neutral' };

  return (
    <Badge variant={current.variant} size={size} dot>
      {current.label}
    </Badge>
  );
};

