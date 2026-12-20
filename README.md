# plughook

## Webhook server for Kasa Smart Plugs

This project launches a webhook server that controls a Kasa smart plug. It's setup to handle a single plug, with only 2 ops - on & off. Why? My son has a nifty neon sign with his Twitch username hanging on his wall. He activates various scenes for his streams with a button on his Elgato Streamdeck. This integrates the control of that device.

You pass a few variables into the container, and have the option to set the hook names (ie you can use random strings to secure access). Check out the included example docker-compose file to see the details. Add an action to your buttons that load a web page in the background, drop in the URL for each of your webhooks, and boom, you're set.

## Plugs and firmware (0.5.0)

As of 0.5.0, plughook uses current python-kasa (0.13). It talks to the plug directly on your LAN; nothing goes through TP-Link's cloud.

- Plugs on older firmware (the original, unauthenticated local protocol) work with no extra settings, same as before.
- Plugs on newer firmware, and Tapo plugs, use TP-Link's newer authenticated local protocol. For those, also pass KASA_USERNAME and KASA_PASSWORD (your TP-Link / Kasa app login).

On the first hook call, plughook sends a UDP discovery probe to PLUG to work out which protocol the plug speaks, and remembers the answer. If your network blocks that, it falls back to connecting directly with the original protocol (the first call takes about 5 seconds longer).

## Settings

- PLUG (required): the plug's hostname or IP address.
- ON_HOOK / OFF_HOOK: the hook names, so the URLs are `http://your-host:8080/hook/ON_HOOK` and `.../hook/OFF_HOOK`. The defaults are `onhook` and `offhook`; use random strings instead.
- KASA_USERNAME / KASA_PASSWORD: only for plugs on newer firmware, see above.
- DEBUG=1 for more detail in the logs.

A hook call answers 200 when the plug switched, 502 if the plug couldn't be reached, and 404 for an unknown hook.

## Health check

The image has a Docker HEALTHCHECK: the container shows as `unhealthy` if the web server stops answering.
