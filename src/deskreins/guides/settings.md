---
name: settings
title: Windows Settings
apps: systemsettings.exe
description: Open any Settings page in one call with ms-settings: links instead of navigating.
---
## Fast paths
Open the page directly with `launch("ms-settings:<page>")`, then observe:
- System: `display`, `sound`, `notifications`, `powersleep`, `batterysaver`, `storagesense`,
  `multitasking`, `about`, `clipboard`, `remote-desktop`
- Devices: `bluetooth`, `printers`, `mousetouchpad`, `typing`, `usb`
- Network: `network-status`, `network-wifi`, `network-ethernet`, `network-vpn`,
  `network-proxy`, `network-airplanemode`
- Personalization: `personalization-background`, `colors`, `lockscreen`, `taskbar`, `fonts`
- Apps: `appsfeatures`, `defaultapps`, `startupapps`, `optionalfeatures`
- Accounts: `yourinfo`, `emailandaccounts`, `signinoptions`
- Time and language: `dateandtime`, `regionformatting`, `regionlanguage`
- Accessibility: `easeofaccess-display`, `easeofaccess-highcontrast`, `easeofaccess-narrator`
- Privacy: `privacy`, `privacy-webcam`, `privacy-microphone`, `privacy-location`
- Update: `windowsupdate`

## Working in Settings
- Toggles are elements with the toggle pattern: one click flips them; the `after:` line says whether the
  value changed. Read the toggle's state in observe before clicking.
- The search box at the top left finds settings by words when no page above fits.
- Some changes ask for administrator rights (a UAC prompt): ask the user to answer it.

## Pitfalls
- Settings may show as ApplicationFrameHost.exe in the windows list: `focus_window("Settings")`
  by title is the reliable way.
- A page name that does not exist opens the Settings home page: check the window title.
