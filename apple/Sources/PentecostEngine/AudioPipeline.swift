import Foundation

public enum AudioMath {
    public static let frameSamples = 512
    public static let sampleRate = 16000

    public static func rmsDB(_ samples: [Float]) -> Double {
        if samples.isEmpty { return -120 }
        var sum = 0.0
        for s in samples { sum += Double(s) * Double(s) }
        let rms = (sum / Double(samples.count)).squareRoot()
        return 20.0 * log10(max(rms, 1e-6))
    }

    /// G.711 mu-law, the encoding the listener page already knows how to play.
    public static func mulawEncode(_ samples: [Float]) -> Data {
        var out = Data(count: samples.count)
        let mu = 255.0
        for (i, raw) in samples.enumerated() {
            let x = Double(min(1, max(-1, raw)))
            let y = (x < 0 ? -1.0 : 1.0) * log(1 + mu * abs(x)) / log(1 + mu)
            let byte = UInt8(min(255, max(0, Int((y + 1.0) * 127.5 + 0.5))))
            out[i] = byte
        }
        return out
    }

    /// Linear resample. Kokoro speaks at 24 kHz. The listener page plays 16 kHz.
    public static func resampleLinear(_ samples: [Float], from sourceRate: Int, to targetRate: Int) -> [Float] {
        if samples.isEmpty || sourceRate <= 0 || targetRate <= 0 || sourceRate == targetRate { return samples }
        let count = Int((Double(samples.count) * Double(targetRate) / Double(sourceRate)).rounded())
        if count <= 0 { return [] }
        var out: [Float] = []
        out.reserveCapacity(count)
        let last = samples.count - 1
        for index in 0..<count {
            let position = Double(index) * Double(sourceRate) / Double(targetRate)
            let left = min(Int(position), last)
            let right = min(left + 1, last)
            let fraction = Float(position - Double(left))
            out.append(samples[left] + (samples[right] - samples[left]) * fraction)
        }
        return out
    }

    /// Read a 16-bit PCM WAV. Returns an empty result when the file is not that shape.
    public static func pcm16(fromWAV data: Data) -> (samples: [Float], rate: Int)? {
        guard data.count >= 44, String(data: data.prefix(4), encoding: .ascii) == "RIFF" else { return nil }
        var offset = 12
        var rate = 0
        var audio: Data?
        while offset + 8 <= data.count {
            let kind = String(data: data.subdata(in: offset..<(offset + 4)), encoding: .ascii) ?? ""
            let size = Int(data.subdata(in: (offset + 4)..<(offset + 8)).withUnsafeBytes { $0.load(as: UInt32.self) }.littleEndian)
            let start = offset + 8
            let end = min(data.count, start + size)
            if kind == "fmt ", end >= start + 16 {
                let bytes = data.subdata(in: start..<end)
                rate = Int(bytes.subdata(in: 4..<8).withUnsafeBytes { $0.load(as: UInt32.self) }.littleEndian)
            } else if kind == "data" {
                audio = data.subdata(in: start..<end)
            }
            offset = start + size + (size % 2)
        }
        guard rate > 0, let audio else { return nil }
        var samples: [Float] = []
        samples.reserveCapacity(audio.count / 2)
        audio.withUnsafeBytes { raw in
            let values = raw.bindMemory(to: Int16.self)
            for value in values {
                samples.append(Float(Int16(littleEndian: value)) / 32767)
            }
        }
        return (samples, rate)
    }

    /// 16-byte header the listener page expects: "PB", sequence, sample rate, language.
    public static func frameHeader(sequence: UInt32, rate: UInt16, language: String) -> Data {
        var data = Data("PB".utf8)
        var seq = sequence.littleEndian
        var hz = rate.littleEndian
        withUnsafeBytes(of: &seq) { data.append(contentsOf: $0) }
        withUnsafeBytes(of: &hz) { data.append(contentsOf: $0) }
        var lang = Array(language.utf8.prefix(8))
        while lang.count < 8 { lang.append(0) }
        data.append(contentsOf: lang)
        return data
    }

    public static func linearResample(_ samples: [Float], from sourceRate: Int, to destRate: Int) -> [Float] {
        if sourceRate == destRate || samples.isEmpty { return samples }
        let n = Int((Double(samples.count) * Double(destRate) / Double(sourceRate)).rounded())
        if n <= 0 { return [] }
        var out = [Float](repeating: 0, count: n)
        let scale = Double(sourceRate) / Double(destRate)
        for i in 0..<n {
            let pos = Double(i) * scale
            let i0 = Int(pos)
            let frac = Float(pos - Double(i0))
            let a = samples[min(i0, samples.count - 1)]
            let b = samples[min(i0 + 1, samples.count - 1)]
            out[i] = a + (b - a) * frac
        }
        return out
    }
}

/// Dependency-free voice activity. A loud frame scores near 1, room noise near 0.
public final class EnergyVAD {
    public var marginDB: Double
    public var floorDB: Double
    private var noiseDB: Double

    public init(marginDB: Double = 12, floorDB: Double = -60) {
        self.marginDB = marginDB
        self.floorDB = floorDB
        self.noiseDB = floorDB
    }

    public func probability(_ frame: [Float]) -> Double {
        let db = AudioMath.rmsDB(frame)
        if db < noiseDB {
            noiseDB = 0.7 * noiseDB + 0.3 * db
        } else {
            noiseDB = 0.995 * noiseDB + 0.005 * db
        }
        let over = db - max(noiseDB, floorDB)
        return 1.0 / (1.0 + exp(-(over - marginDB) / 2.0))
    }
}

public struct SpeechSegment {
    public var samples: [Float]
    public var startSeconds: Double
    public var endSeconds: Double
    public var isFinal: Bool
    public var id: Int
    public var cut: String
}

public struct SegmenterConfig {
    public var threshold: Double = 0.5
    public var minSilenceMS: Int = 450
    public var minSpeechMS: Int = 250
    public var maxSegmentSeconds: Double = 7
    public var partialIntervalSeconds: Double = 1
    public var padMS: Int = 160

    public init() {}
}

/// Cuts a 16 kHz stream into phrases. Final cuts happen on a pause or at the length limit.
public final class Segmenter {
    public var config: SegmenterConfig
    public var levelDB: Double = -120
    private let vad: EnergyVAD
    private let onSegment: (SpeechSegment) -> Void
    private var pending: [Float] = []
    private var frames: [[Float]] = []
    private var preroll: [[Float]] = []
    private var inSpeech = false
    private var silenceFrames = 0
    private var speechFrames = 0
    private var clock = 0.0
    private var segmentStart = 0.0
    private var lastPartial = 0.0
    private var nextID = 0

    public init(config: SegmenterConfig = SegmenterConfig(), vad: EnergyVAD = EnergyVAD(),
                onSegment: @escaping (SpeechSegment) -> Void) {
        self.config = config
        self.vad = vad
        self.onSegment = onSegment
    }

    private var frameSeconds: Double { Double(AudioMath.frameSamples) / Double(AudioMath.sampleRate) }

    public func feed(_ audio: [Float]) {
        pending.append(contentsOf: audio)
        let frame = AudioMath.frameSamples
        var index = 0
        while index + frame <= pending.count {
            let slice = Array(pending[index..<(index + frame)])
            consume(slice)
            index += frame
        }
        pending.removeFirst(index)
    }

    public func flush() {
        if inSpeech && Double(speechFrames) * frameSeconds * 1000 >= Double(config.minSpeechMS) {
            emitFinal(cut: "flush")
        }
        reset()
    }

    private func consume(_ frame: [Float]) {
        let p = vad.probability(frame)
        levelDB = AudioMath.rmsDB(frame)
        clock += frameSeconds
        let speech = p >= config.threshold
        let padFrames = max(1, Int(Double(config.padMS) / 1000.0 / frameSeconds))
        if !inSpeech {
            preroll.append(frame)
            if preroll.count > padFrames { preroll.removeFirst() }
            if speech {
                inSpeech = true
                frames = preroll
                preroll = []
                segmentStart = clock - Double(frames.count) * frameSeconds
                lastPartial = clock
                speechFrames = 1
                silenceFrames = 0
            }
            return
        }
        frames.append(frame)
        if speech {
            speechFrames += 1
            silenceFrames = 0
        } else {
            silenceFrames += 1
        }
        let duration = Double(frames.count) * frameSeconds
        if Double(silenceFrames) * frameSeconds * 1000 >= Double(config.minSilenceMS) {
            if Double(speechFrames) * frameSeconds * 1000 >= Double(config.minSpeechMS) {
                let keep = max(0, silenceFrames - padFrames)
                if keep > 0 && keep < frames.count {
                    frames.removeLast(keep)
                }
                emitFinal(cut: "pause")
            }
            reset()
            return
        }
        if duration >= config.maxSegmentSeconds {
            emitFinal(cut: "maxlen")
            reset()
            return
        }
        if config.partialIntervalSeconds > 0 && clock - lastPartial >= config.partialIntervalSeconds {
            lastPartial = clock
            onSegment(SpeechSegment(samples: frames.flatMap { $0 }, startSeconds: segmentStart,
                                    endSeconds: clock, isFinal: false, id: nextID + 1, cut: "partial"))
        }
    }

    private func emitFinal(cut: String) {
        nextID += 1
        let samples = frames.flatMap { $0 }
        let end = segmentStart + Double(samples.count) / Double(AudioMath.sampleRate)
        onSegment(SpeechSegment(samples: samples, startSeconds: segmentStart, endSeconds: end, isFinal: true, id: nextID, cut: cut))
    }

    private func reset() {
        inSpeech = false
        frames = []
        silenceFrames = 0
        speechFrames = 0
    }
}
