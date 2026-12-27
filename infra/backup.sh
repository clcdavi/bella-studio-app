#!/bin/sh
# Backup diario de la base y las fotos. Un volcado fallido nunca reemplaza ni borra uno bueno.
set -u

DIR=${BACKUP_DIR:-/backups}
MEDIA=${MEDIA_DIR:-/media}
DB_DAYS=14
MEDIA_DAYS=3
umask 077

run_backup() {
  day=$(date +%F)
  rm -f "$DIR"/*.tmp

  # pg_dump comprime solo: sin tubería, su código de error no se pierde.
  pg_dump -Z 6 -f "$DIR/db.tmp" || return 1
  gzip -t "$DIR/db.tmp" || return 1
  mv "$DIR/db.tmp" "$DIR/bella-$day.sql.gz"

  if [ -d "$MEDIA" ]; then
    tar -czf "$DIR/media.tmp" -C "$MEDIA" . || return 1
    mv "$DIR/media.tmp" "$DIR/media-$day.tar.gz"
  fi

  # Solo se rota después de un backup completo.
  find "$DIR" -name 'bella-*.sql.gz' -mtime +$DB_DAYS -exec rm -f {} +
  find "$DIR" -name 'media-*.tar.gz' -mtime +$MEDIA_DAYS -exec rm -f {} +
  touch "$DIR/.last-success"
}

if [ "${1:-}" = once ]; then
  run_backup
  exit
fi

while true; do
  if run_backup; then
    echo "Backup OK $(date)"
    sleep 86400
  else
    echo "ERROR: backup fallido $(date). Reintento en 15 minutos." >&2
    sleep 900
  fi
done
