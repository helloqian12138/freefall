import Foundation

/// Local end-of-speech detection for the mic's 40 ms, 24 kHz PCM chunks.
/// Keep a short lead-in so we don't cut off the first syllable.
public struct HandsFreeAudio {
    private var leadIn: [Data] = []
    private var utterance: [Data] = []
    private var speechChunks = 0
    private var quietChunks = 0
    private var noiseFloor = 0.002
    public private(set) var tooLong = false

    public init() {}
    public var isSpeaking: Bool { !utterance.isEmpty }

    public mutating func reset() {
        leadIn.removeAll(keepingCapacity: true)
        utterance.removeAll(keepingCapacity: true)
        speechChunks = 0
        quietChunks = 0
        tooLong = false
    }

    public mutating func append(_ chunk: Data) -> [Data]? {
        guard chunk.count == 1_920 else { return nil }
        let rms = chunk.withUnsafeBytes { bytes -> Double in
            var squares = 0.0
            for i in stride(from: 0, to: bytes.count, by: 2) {
                let bits = UInt16(bytes[i]) | (UInt16(bytes[i + 1]) << 8)
                let sample = Double(Int16(bitPattern: bits)) / 32768
                squares += sample * sample
            }
            return (squares / 960).squareRoot()
        }
        let inUtterance = isSpeaking || tooLong
        let speech = rms >= max(inUtterance ? 0.005 : 0.009, noiseFloor * (inUtterance ? 2.1 : 3))
        if tooLong {
            quietChunks = speech ? 0 : quietChunks + 1
            if quietChunks >= 20 { reset() }
            return nil
        }
        if !isSpeaking {
            leadIn.append(chunk)
            if leadIn.count > 8 { leadIn.removeFirst() }
            speechChunks = speech ? speechChunks + 1 : 0
            if speechChunks >= 3 {
                utterance = leadIn
                leadIn.removeAll(keepingCapacity: true)
            } else if !speech {
                noiseFloor = 0.97 * noiseFloor + 0.03 * min(rms, 0.018)
            }
            return nil
        }
        utterance.append(chunk)
        if speech { speechChunks += 1 }
        quietChunks = speech ? 0 : quietChunks + 1
        if quietChunks < 20 {
            if utterance.count >= 750 {
                utterance.removeAll(keepingCapacity: true)
                tooLong = true
            }
            return nil
        }
        let result = speechChunks >= 6 ? Array(utterance.dropLast(max(0, quietChunks - 5))) : nil
        reset()
        return result
    }
}
