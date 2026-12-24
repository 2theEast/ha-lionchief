# Lionel LionChief for Home Assistant

Local Bluetooth control of Lionel LionChief Bluetooth engines (the ones that pair with the LionChief or Cab3 app). No cloud, no app, no command base.

Home Assistant connects to the engine as soon as it powers on, which also stops the engine's pairing beep.

## What you get

| Entity | Type | What it does |
|---|---|---|
| Speed | number (0–31) | Throttle, in the engine's own steps |
| Direction | select | Forward / Reverse |
| Bell | switch | Bell ringing on or off |
| Headlight | switch | Headlight on or off |
| Horn | button | 1.5 s horn or whistle blast |
| Announcement | button | Conductor announcement |
| Announcement number | number (config) | Which saying the button plays; 0 is random. See [docs/SOUNDS.md](docs/SOUNDS.md) |
| Volume | number (config) | Overall volume in %. The engine has 8 steps (0–7), so nearby values sound the same. Can be set with the engine off; sent again on every connect |
| Horn, Bell, Announcement and Engine volume | number (config) | Volume of each sound in %, on top of the overall volume. Same 8 steps; sent again on every connect |
| Horn pitch, Bell pitch | number (config) | -2 to 2 steps either side of normal. Not yet confirmed on the Winter Wonderland engine |
| Smoke | switch | Smoke unit on or off. Not yet confirmed on the Winter Wonderland engine |
| Speed limit | number (config) | The fastest speed Home Assistant will send, 1 to 31 |
| Stop | button | Speed to 0 at once (ignores momentum) |
| Momentum | select (config) | Off / Low / Medium / High: about 0, 5, 10 or 20 s from stopped to full speed. HA eases the speed one step at a time |
| Keep connected | switch (config) | On: HA holds the engine and reconnects on power-up. Off: HA lets go so the Cab3 app can pair |

The engine sends nothing back, so the states shown are what Home Assistant last sent. They reset to stopped/forward each time the engine connects, because the engine itself starts that way.

## Requirements

- Home Assistant with working Bluetooth: a local adapter or an ESPHome Bluetooth proxy within range of the track.
- A LionChief, LionChief+ or FlyerChief engine with Bluetooth.

## Install

HACS → three-dot menu → Custom repositories → add this repo's URL, category Integration → install **Lionel LionChief** → restart Home Assistant.

Or copy `custom_components/lionchief` into your `config/custom_components` folder and restart.

## Add the engine

Power the engine on and close the Cab3 app. Home Assistant shows it under **Settings → Devices & services → Discovered**. Select **Add**.

If it does not show up: **Add integration → Lionel LionChief**, then pick it from the list.

## Using the phone app too

The engine takes one Bluetooth connection at a time. Turn **Keep connected** off to hand it to the Cab3 app; turn it back on to take it back.

## Protocol

Commands go to characteristic `08590f7e-db05-467e-8757-72f6faeb13d4` as `00 <cmd> <args> <checksum>`, where the checksum makes command + args + checksum sum to 0 mod 256. Protocol details from [Property404/lionchief-controller](https://github.com/Property404/lionchief-controller) and [thetestgame/pyLionChief](https://github.com/thetestgame/pyLionChief), both MIT. The master volume command (`4c`, 0–7) and the per-sound volumes (`44 <sound> <0-7>`) follow [natwilson/lionchief-ble](https://github.com/natwilson/lionchief-ble), which tested them on a real engine. The optional pitch byte and the smoke command (`50`) come from Property404.

Not affiliated with Lionel.

## About this project

I'm building this with help from Claude, Anthropic's AI assistant, as a way to learn how Home Assistant integrations work. Claude wrote most of the first version; I'm testing it on my own layout and learning the code as it develops. Issues and suggestions are welcome.

## License

MIT
