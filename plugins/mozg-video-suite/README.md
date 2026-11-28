![mozg-video](../../docs/images/banner-mozg-video.jpg)

# mozg-video-suite

A bundle that installs the six plugins of the `mozg-video` marketplace together: `davinci-resolve`, `fal-media`, `dramaturgy`, `publish`, `ffmpeg-render` and `animation`. It holds no skills or code of its own.

```bash
claude plugin marketplace add DoctorMozg/mozg-video-plugins
claude plugin install mozg-video-suite@mozg-video --scope project
```

Version 0.47.0. Updating the bundle alone leaves its plugins at their old version, so update each plugin by name as well. The steps are in [docs/getting-started.md](../../docs/getting-started.md).

See the [root README](../../README.md) for what the plugins do and the [docs](../../docs/README.md) for the rest.
