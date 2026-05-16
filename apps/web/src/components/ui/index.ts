/**
 * Barrel re-export for all UI primitives.
 *
 * Consumers do:
 *   import { Button, Card, CardHeader, Input } from '@/components/ui';
 *
 * Each module's default exports + named exports flow through here. We
 * deliberately re-export every named symbol so the IDE auto-imports
 * land on the barrel and not the underlying file.
 */

export * from './avatar';
export * from './badge';
export * from './button';
export * from './card';
export * from './checkbox';
export * from './dialog';
export * from './dropdown-menu';
export * from './input';
export * from './label';
export * from './select';
export * from './separator';
export * from './skeleton';
export * from './switch';
export * from './table';
export * from './tabs';
export * from './textarea';
export * from './toast';
export * from './tooltip';
