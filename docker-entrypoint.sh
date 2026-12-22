#!/bin/sh
# Bring the database up to date, then start the given command.
# exec makes the server receive Docker's stop signal, so it shuts down cleanly.
set -e
alembic upgrade head
exec "$@"
