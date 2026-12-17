import { format, parseISO } from 'date-fns';

export const formatDate = (iso: string): string => format(parseISO(iso), 'dd/MM/yyyy HH:mm');
