# KNAON Label Printer for Home Assistant

Print labels, calendars, weather, shopping lists and pictures from Home Assistant on a
KNAON Y813BT 4x6 inch thermal printer, over Bluetooth. No cloud, no phone app.

![Sample labels](docs/labels.png)

## Printers

| Printer | Status |
|---|---|
| KNAON Y813BT, 4x6 inch labels with gaps | Works |
| Other printers that take TSPL on Bluetooth service `18f0` | May work, not tested. You can pick them when adding the integration by hand. |

This project is not affiliated with KNAON.

## Install

You need Home Assistant 2026.3 or newer, and a Bluetooth adapter or an active
[ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) near the printer.

1. Add this repository, `https://github.com/jrutlen/ha-knaon-printer`:
   - **Home Assistant 2026.11 or newer:** **Settings → Marketplace → Add from link**.
   - **Older versions:** in [HACS](https://hacs.xyz), open the three-dot menu, then
     **Custom repositories**, and choose type **Integration**.
2. Download it.
3. Restart Home Assistant.
4. Turn the printer on and close its phone app. It shows up under
   **Settings → Devices & services**.

To install by hand, copy `custom_components/knaon_printer` into your `custom_components` folder.

Label size, gap, darkness, print position and Bluetooth speed are under **Configure**. If
prints sit a little off centre, move them there. The built-in labels
are designed for 4x6 and scale with the label width.

## Built-in labels

Every label below is drawn with made-up data, exactly as it prints.

<table>
<tr>
<td align="center" width="33%"><img src="docs/calendar-day.png" alt="Day planner" width="260"><br><b>Day planner</b><br><code>print_calendar</code></td>
<td align="center" width="33%"><img src="docs/calendar-week.png" alt="Weekly agenda" width="260"><br><b>Weekly agenda</b><br><code>print_calendar</code><br><code>view: week</code></td>
<td align="center" width="33%"><img src="docs/weather-today.png" alt="Today's weather" width="260"><br><b>Today's weather</b><br><code>print_weather</code></td>
</tr>
<tr>
<td align="center" width="33%"><img src="docs/weather-week.png" alt="Weekly weather" width="260"><br><b>Weekly weather</b><br><code>print_weather</code><br><code>view: week</code></td>
<td align="center" width="33%"><img src="docs/briefing.png" alt="Daily briefing" width="260"><br><b>Daily briefing</b><br><code>print_briefing</code></td>
<td align="center" width="33%"><img src="docs/list.png" alt="Checklist" width="260"><br><b>Checklist</b><br><code>print_list</code></td>
</tr>
<tr>
<td align="center" width="33%"><img src="docs/note.png" alt="Note" width="260"><br><b>Note</b><br><code>print_note</code></td>
<td align="center" width="33%"><img src="docs/tag.png" alt="Storage tag" width="260"><br><b>Storage tag</b><br><code>print_tag</code></td>
<td align="center" width="33%"><img src="docs/wifi.png" alt="Guest Wi-Fi" width="260"><br><b>Guest Wi-Fi</b><br><code>print_wifi</code></td>
</tr>
</table>

| Action | Prints |
|---|---|
| `knaon_printer.print_calendar` | A day planner with an hour grid, or an agenda of the coming days (`view: week`). Takes several calendars and prints duplicate events once. |
| `knaon_printer.print_weather` | Today and the next hours, or the coming week (`view: week`) |
| `knaon_printer.print_briefing` | Today's weather, schedule and to-dos on one label. Leave a part out by not giving its entity. |
| `knaon_printer.print_list` | Open items of a to-do list, or your own items, with checkboxes and blank lines to write on |
| `knaon_printer.print_note` | A message, as large as it fits |
| `knaon_printer.print_tag` | A storage tag: QR code, big name, two small texts |
| `knaon_printer.print_wifi` | A QR code that joins your Wi-Fi |

Print the day every morning:

```yaml
triggers:
  - trigger: time
    at: "06:45:00"
actions:
  - action: knaon_printer.print_briefing
    data:
      weather_entity: weather.home
      calendar_entity:
        - calendar.family
        - calendar.work
      todo_entity: todo.shopping_list
```

Print tomorrow's planner:

```yaml
action: knaon_printer.print_calendar
data:
  calendar_entity: calendar.family
  start_date: "{{ (now() + timedelta(days=1)).date() }}"
```

## Your own labels

### Draw one: `print_label`

Takes a list of [imagespec](https://github.com/eigger/imagespec/blob/main/docs/elements.md)
elements: text, QR codes, barcodes, icons, shapes, charts and images. The
[Niimbot integration](https://github.com/eigger/hass-niimbot) uses the same format.
Positions are in dots, 8 per mm, so a 4x6 label is 808 x 1219. Use `rotate: 90` to draw in
landscape.

```yaml
action: knaon_printer.print_label
data:
  payload:
    - type: text_fit
      x: 40
      y: 60
      width: 728
      height: 200
      value: FRAGILE
      size: 190
      align: center
    - type: barcode
      x: 120
      y: 400
      data: "123456789"
      code: code128
```

<img src="docs/custom.png" alt="The label from this example" width="200">

Fonts: `Lexend-Regular.ttf` (default), `Lexend-Bold.ttf`, `Poppins-Bold.ttf`,
`Roboto-Medium.ttf`, and any font file you put in `/config/www/fonts`.

### Send a picture: `print_image`

Prints a `url`, a local `path`, or a camera or image entity (`image_entity`), scaled to fit
the label. Turn `dither` off for line art, text and codes.

```yaml
action: knaon_printer.print_image
data:
  path: /config/www/label.png
  dither: false
```

### From another app

Any app that can call a webhook can print. This takes `{"name": "...", "url": "..."}`:

```yaml
triggers:
  - trigger: webhook
    webhook_id: pick-a-long-random-id
    allowed_methods: [POST]
    local_only: true
actions:
  - action: knaon_printer.print_tag
    data:
      name: "{{ trigger.json.name }}"
      qr: "{{ trigger.json.url }}"
mode: queued
```

## Options for every print action

- `preview: true` returns the labels as PNG data URLs and prints nothing.
- `copies` and `density` (0 to 15) apply to that job.
- `device_id` picks the printer if you have more than one.

## Good to know

- **The printer doesn't report errors over Bluetooth.** If it is out of labels or the cover
  is open, the action still succeeds.
- A full label takes around 20 seconds to send. If prints come out garbled, raise the pause
  between Bluetooth packets under **Configure**.
- "Printer is not visible": turn it on and close the phone app. The printer accepts one
  connection at a time.
- The built-in labels are in English, and emoji are left out because the fonts have none.

## Protocol

The printer takes [TSPL](https://www.tscprinters.com) commands on characteristic `2af1` of
service `18f0`, without pairing. Labels are sent as `BITMAP` commands, where a 0 bit prints
black. `knaon_printer.send_raw` sends your own TSPL commands and returns any replies, which
helps when trying another printer.

## Licence

MIT. The bundled fonts have their own licences, next to the font files: Lexend and Poppins
(SIL Open Font License 1.1) and Roboto (Apache License 2.0).
