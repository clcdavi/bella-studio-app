import { Image } from 'expo-image';
import { type ReactNode, useRef, useState } from 'react';
import { type GestureResponderEvent, StyleSheet, View } from 'react-native';
import Svg, { Circle, Defs, Image as SvgImage, Mask, Path } from 'react-native-svg';

import { DISC, discBox } from './loyalty-card';
import { Text } from './text';

const RADIUS = 104;
const BRUSH = 46;
const GRID = 14;
/** Con esta parte raspada se descubre todo: nadie quiere limpiar hasta el borde. */
const ENOUGH = 0.5;

const box = discBox(RADIUS);
const CENTER = box.offset;
const cellSize = (2 * RADIUS) / GRID;
const cells = Array.from({ length: GRID * GRID }, (_, i) => ({
  x: CENTER - RADIUS + ((i % GRID) + 0.5) * cellSize,
  y: CENTER - RADIUS + (Math.floor(i / GRID) + 0.5) * cellSize,
})).filter((c) => Math.hypot(c.x - CENTER, c.y - CENTER) < RADIUS - 6);

type Point = { x: number; y: number };

/**
 * Disco para raspar con el dedo o el mouse. `children` es lo que hay debajo.
 * Para reiniciarlo, cambiar su `key`.
 */
export function ScratchDisc({
  children,
  open,
  onScratching,
  onEnough,
}: {
  children: ReactNode;
  /** Descubierto por completo. */
  open: boolean;
  /** Avisa cuándo hay un dedo raspando, para frenar el scroll de la pantalla. */
  onScratching: (active: boolean) => void;
  onEnough: () => void;
}) {
  const [path, setPath] = useState('');
  const last = useRef<Point | null>(null);
  const cleared = useRef(new Set<number>());
  const finished = useRef(false);

  function rub(e: GestureResponderEvent, start: boolean) {
    const to = { x: e.nativeEvent.locationX, y: e.nativeEvent.locationY };
    const from = start || !last.current ? to : last.current;
    last.current = to;
    const steps = Math.max(1, Math.ceil(Math.hypot(to.x - from.x, to.y - from.y) / (BRUSH / 4)));
    for (let i = 0; i <= steps; i++) {
      const x = from.x + ((to.x - from.x) * i) / steps;
      const y = from.y + ((to.y - from.y) * i) / steps;
      cells.forEach((c, n) => {
        if (Math.hypot(c.x - x, c.y - y) < BRUSH / 2) cleared.current.add(n);
      });
    }
    const point = `${to.x.toFixed(1)} ${to.y.toFixed(1)}`;
    // El tramo mínimo hace que un toque sin mover también deje marca.
    setPath((p) => (start ? `${p}M${point}l0.1 0` : `${p}L${point}`));
    if (!finished.current && cleared.current.size / cells.length >= ENOUGH) {
      finished.current = true;
      onEnough();
    }
  }

  function release() {
    last.current = null;
    onScratching(false);
  }

  return (
    <View style={s.wrap}>
      <Image source={DISC.plaster} style={StyleSheet.absoluteFill} />
      <View style={s.content}>{children}</View>
      {open ? null : (
        <>
          <View pointerEvents="none" style={StyleSheet.absoluteFill}>
            <Svg width={box.size} height={box.size}>
              <Defs>
                <Mask id="raspado" maskUnits="userSpaceOnUse" x={0} y={0} width={box.size} height={box.size}>
                  <Circle cx={CENTER} cy={CENTER} r={RADIUS} fill="#fff" />
                  <Path
                    d={path}
                    stroke="#000"
                    strokeWidth={BRUSH}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    fill="none"
                  />
                </Mask>
              </Defs>
              <SvgImage href={DISC.copper} width={box.size} height={box.size} mask="url(#raspado)" />
            </Svg>
          </View>
          {path ? null : (
            <View pointerEvents="none" style={s.content}>
              <Text style={s.hint}>Raspá acá</Text>
            </View>
          )}
          <View
            testID="raspar"
            style={[StyleSheet.absoluteFill, s.touch]}
            onStartShouldSetResponder={() => true}
            onMoveShouldSetResponder={() => true}
            onResponderTerminationRequest={() => false}
            onResponderGrant={(e) => {
              onScratching(true);
              rub(e, true);
            }}
            onResponderMove={(e) => rub(e, false)}
            onResponderRelease={release}
            onResponderTerminate={release}
          />
        </>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  // El centro del disco queda en el centro del bloque (la sombra cae a la derecha y abajo).
  wrap: {
    width: box.size,
    height: box.size,
    marginLeft: box.size - 2 * CENTER,
  },
  content: {
    position: 'absolute',
    left: CENTER - RADIUS,
    top: CENTER - RADIUS,
    width: 2 * RADIUS,
    height: 2 * RADIUS,
    alignItems: 'center',
    justifyContent: 'center',
  },
  hint: { color: '#FFF4EC', fontSize: 20, fontWeight: '700', letterSpacing: 0.2 },
  // En web evita que el navegador tome el gesto como scroll o seleccione texto.
  touch: { touchAction: 'none', userSelect: 'none', cursor: 'pointer' } as object,
});
