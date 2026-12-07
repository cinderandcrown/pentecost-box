# Audio input

## Best source
Take a feed from the soundboard (aux send, record out, or matrix out) into a small USB audio interface.
A clean feed matters more than any model upgrade. Avoid a microphone in the room: echo and crowd noise
make words harder to recognize.

## Level
While the pastor speaks, the meter should sit in the green, around -30 to -12 dB. Below -60 dB the
box hears silence. Near 0 dB the sound distorts. Adjust the soundboard send, or the input gain in Setup.

## Nobody can hear anything
1. Check that a session is running (press Start).
2. Check the input meter moves when someone speaks. If not, check the cable and the input chosen in Setup.
3. If captions appear but there is no voice, the listener must tap Listen on the phone; phones need a
   tap before they can play sound. Check the phone volume and earbuds.
4. Some languages are captions-only because no voice is installed for them.

## Phones with the screen locked
Live audio uses the low-delay player, which most phones pause when the screen locks. Listeners who want
to keep the phone in a pocket can switch to Pocket mode on the page; it adds about 2 seconds of delay.

## HDMI from a soundboard or camera
Computers have no HDMI input. Use a USB HDMI capture device: HDMI from the soundboard or camera goes in,
USB goes to the box, and it appears as an audio input marked HDMI in Setup. HDMI audio is usually stereo
at 48 kHz; set channel to -1 to mix both sides, or 0/1 if the pastor's mic is only on the left or right.
Many cameras put only their built-in mic on HDMI; set the camera to pass its line input, or take the
feed from the soundboard instead. HDMI from a camera can arrive a fraction of a second late; that adds to
the caption delay but does not affect accuracy.

## Elgato capture devices
Elgato says the Cam Link 4K, Cam Link, HD60 X, HD60 S+, 4K X, 4K S and Neo are plug-and-play "UVC" devices
on Windows: no driver, and their HDMI audio appears as a normal input. The HD60 S, HD60, Game Capture HD,
4K60 S+ and the internal Pro cards need Elgato's driver on Windows (install Elgato's capture utility once).
Close OBS, Elgato's app or Zoom before starting: on some systems only one program can use the device.
If the device's audio does not appear in the list, enter it as an ffmpeg source in Setup, for example
ffmpeg:dshow:audio=Cam Link 4K on Windows or ffmpeg:alsa:hw:2,0 on the Jetson and GX10.

## Cameras over USB-C (Nikon, RED and others)
Some cameras can stream over USB-C or Thunderbolt in a "webcam" mode (USB Video/Audio Class). Then the
camera's audio shows up as an input in Setup with no capture card; pick it and press Test input.
Whether audio travels over USB depends on the camera model and firmware: many cameras use USB only for
control, charging or file transfer. If the meter stays silent, take the camera's HDMI or SDI out through a
capture device, or better, the soundboard feed.
