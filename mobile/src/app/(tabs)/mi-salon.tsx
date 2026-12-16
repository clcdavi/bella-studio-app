import { View } from 'react-native';

import { colors } from '@/components/theme';
import { EmptyState } from '@/components/ui';

// Panel del dueño: se completa en la fase 3.
export default function MySalon() {
  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <EmptyState icon="construct-outline" title="Panel del salón" text="Próximamente." />
    </View>
  );
}
