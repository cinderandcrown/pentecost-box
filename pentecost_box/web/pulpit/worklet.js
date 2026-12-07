// Runs on the audio thread: downsample the mic to 16 kHz mono and hand back 100 ms Int16 chunks.
// Each output sample is the average of the input samples it covers (a simple low-pass that avoids harsh aliasing).
class PbCapture extends AudioWorkletProcessor {
  constructor() { super(); this.ratio = sampleRate / 16000; this.pos = 0; this.acc = 0; this.cnt = 0;
    this.buf = new Int16Array(1600); this.n = 0; this.sum = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0]; if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      this.acc += ch[i]; this.cnt += 1; this.pos += 1;
      if (this.pos >= this.ratio) {
        this.pos -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.acc / this.cnt)); this.acc = 0; this.cnt = 0;
        this.sum += v * v; this.buf[this.n++] = v < 0 ? v * 0x8000 : v * 0x7fff;
        if (this.n === this.buf.length) {
          const rms = Math.sqrt(this.sum / this.n);
          this.port.postMessage({ pcm: this.buf.buffer, db: rms > 0 ? 20 * Math.log10(rms) : -120 }, [this.buf.buffer]);
          this.buf = new Int16Array(1600); this.n = 0; this.sum = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("pb-capture", PbCapture);
