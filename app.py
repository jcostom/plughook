#!/usr/bin/env python3
"""plughook - webhook server that switches a Kasa smart plug on and off."""

import asyncio
import logging
import os
import signal
import sys
import threading
import urllib.request

from flask import Flask
from kasa import (AuthenticationError, Credentials, Device, DeviceConfig,
                  Discover, KasaException)

VER = '0.5.0'
APP_VERSION = f'plughook/{VER}'
PORT = 8080
PLUG_TIMEOUT = 10  # seconds for each plug request

logger = logging.getLogger('plughook')


# --- Configuration ---

def env(name: str, default: str = '') -> str:
    return os.getenv(name) or default


def env_flag(name: str) -> bool:
    return env(name, default='0') not in ('0', 'false', 'False', 'no')


def load_settings() -> dict:
    s = {
        'plug': env('PLUG'),
        'kasa_username': env('KASA_USERNAME'),
        'kasa_password': env('KASA_PASSWORD'),
        'on_hook': env('ON_HOOK', default='onhook'),
        'off_hook': env('OFF_HOOK', default='offhook'),
    }
    if not s['plug']:
        raise ValueError('PLUG is required')
    if bool(s['kasa_username']) != bool(s['kasa_password']):
        raise ValueError('set both KASA_USERNAME and KASA_PASSWORD, or neither')
    if s['on_hook'] == s['off_hook']:
        raise ValueError('ON_HOOK and OFF_HOOK must be different')
    return s


# --- The plug ---

class Plug:
    """Switches the plug. Remembers which protocol worked, so only the first
    request has to discover it."""

    def __init__(self, host: str, username: str = '', password: str = ''):
        self.host = host
        self.credentials = Credentials(username, password) if username else None
        self.config: DeviceConfig | None = None  # what worked last time
        self.lock = threading.Lock()  # one command at a time

    async def _connect(self) -> Device:
        if self.config is not None:
            return await Device.connect(config=self.config)

        # Discovery works out which protocol the plug speaks: older firmware
        # uses the original local protocol, newer firmware (and Tapo) KLAP,
        # which needs your TP-Link account details.
        dev = None
        try:
            dev = await Discover.discover_single(self.host, credentials=self.credentials,
                                                 timeout=PLUG_TIMEOUT)
        except AuthenticationError:
            raise
        except KasaException as e:
            logger.debug(f'Discovery of {self.host} failed: {e}')
        if dev is None:
            # Discovery uses UDP, which some networks block. Fall back to
            # connecting directly with the original protocol.
            logger.debug(f'Connecting to {self.host} directly.')
            dev = await Device.connect(config=DeviceConfig(
                host=self.host, credentials=self.credentials, timeout=PLUG_TIMEOUT))
        return dev

    async def _switch(self, on: bool) -> None:
        dev = await self._connect()
        try:
            await dev.update()
            if self.config is None:
                logger.info(f'Connected to {dev.alias!r} ({dev.model}) at {self.host}.')
            self.config = dev.config
            await (dev.turn_on() if on else dev.turn_off())
        finally:
            await dev.disconnect()

    def switch(self, on: bool) -> None:
        with self.lock:
            asyncio.run(self._switch(on))


# --- Web server ---

def create_app(s: dict) -> Flask:
    app = Flask(__name__)
    plug = Plug(s['plug'], s['kasa_username'], s['kasa_password'])

    @app.route('/')
    def index():
        return 'Get Lost!'

    @app.route('/hook/<command>')
    def parse_hook(command):
        if command == s['on_hook']:
            on = True
        elif command == s['off_hook']:
            on = False
        else:
            logger.debug('Request for an unknown hook.')
            return 'Hook Not Found!', 404

        state = 'on' if on else 'off'
        try:
            plug.switch(on)
        except AuthenticationError as e:
            logger.warning(f'Plug rejected the login ({e}). '
                           'Check KASA_USERNAME / KASA_PASSWORD.')
            return 'Plug rejected the login.', 502
        except (KasaException, OSError, asyncio.TimeoutError) as e:
            logger.warning(f'Could not switch plug {s["plug"]} {state}: {e}')
            return f'Could not switch plug {state}.', 502
        logger.info(f'Plug turned {state}.')
        return f'Plug turned {state}.'

    return app


def healthcheck() -> int:
    """Exit status for Docker's HEALTHCHECK: 0 if the web server answers."""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=5) as r:
            return 0 if r.status == 200 else 1
    except OSError:
        return 1


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == '--healthcheck':
        return healthcheck()

    debug = env_flag('DEBUG')
    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO,
                        format='[%(levelname)s] %(asctime)s %(message)s',
                        datefmt='[%d %b %Y %H:%M:%S %Z]')
    # Protocol chatter at DEBUG; keep it quiet so DEBUG=1 stays readable.
    for name in ('kasa', 'asyncio'):
        logging.getLogger(name).setLevel(logging.WARNING)

    logger.info(f'Startup: {APP_VERSION}')
    try:
        s = load_settings()
    except ValueError as e:
        logger.error(f'Configuration error: {e}. Exiting.')
        return 1

    # As PID 1 in a container, SIGTERM is ignored unless handled, and
    # docker stop would wait 10 seconds and then kill the server.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    from waitress import serve
    try:
        serve(create_app(s), port=PORT)
    except (SystemExit, KeyboardInterrupt):
        pass
    logger.info('Stopped.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
