class RetaivoPcm16CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.inputSamples = [];
    this.sourceOffset = 0;
    this.outputFrame = [];
    this.sourceStep = sampleRate / 16000;
  }

  process(inputs, outputs) {
    const outputChannels = outputs[0] || [];
    outputChannels.forEach((channel) => channel.fill(0));

    const inputChannels = inputs[0] || [];
    if (inputChannels.length === 0) return true;

    const sampleCount = inputChannels[0].length;
    for (let index = 0; index < sampleCount; index += 1) {
      let sample = 0;
      inputChannels.forEach((channel) => {
        sample += channel[index] || 0;
      });
      this.inputSamples.push(sample / inputChannels.length);
    }

    while (this.sourceOffset + 1 < this.inputSamples.length) {
      const lower = Math.floor(this.sourceOffset);
      const fraction = this.sourceOffset - lower;
      const start = this.inputSamples[lower];
      const end = this.inputSamples[lower + 1];
      this.outputFrame.push(start + (end - start) * fraction);
      this.sourceOffset += this.sourceStep;

      if (this.outputFrame.length === 320) {
        this.sendFrame();
      }
    }

    const consumed = Math.floor(this.sourceOffset);
    if (consumed > 0) {
      this.inputSamples = this.inputSamples.slice(consumed);
      this.sourceOffset -= consumed;
    }
    return true;
  }

  sendFrame() {
    const pcm16 = new ArrayBuffer(640);
    const view = new DataView(pcm16);
    this.outputFrame.forEach((sample, index) => {
      const clamped = Math.max(-1, Math.min(1, sample));
      const pcmSample = clamped < 0 ? clamped * 32768 : clamped * 32767;
      view.setInt16(index * 2, Math.round(pcmSample), true);
    });
    this.outputFrame = [];
    this.port.postMessage({ type: "audio", pcm16 }, [pcm16]);
  }
}

registerProcessor("retaivo-pcm16-capture", RetaivoPcm16CaptureProcessor);
