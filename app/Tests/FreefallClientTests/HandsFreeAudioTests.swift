import Foundation
import FreefallClient
import Testing

@Test func handsFreeWaitsForTheEndOfSpeechAndDiscardsMostTrailingSilence() {
    var detector = HandsFreeAudio()
    let silence = Data(repeating: 0, count: 1_920)
    let speech = PCMChunker.littleEndian(Array(repeating: Int16(3_000), count: 960))
    for _ in 0..<12 { #expect(detector.append(silence) == nil) }
    for _ in 0..<10 { #expect(detector.append(speech) == nil) }
    #expect(detector.isSpeaking)
    for _ in 0..<19 { #expect(detector.append(silence) == nil) }
    let completed = detector.append(silence)
    #expect(completed?.count == 20)
    #expect(completed?.filter { $0 == speech }.count == 10)
    #expect(!detector.isSpeaking)
    for _ in 0..<25 { #expect(detector.append(silence) == nil) }
}

@Test func mutingDiscardsAnUnfinishedUtterance() {
    var detector = HandsFreeAudio()
    let speech = PCMChunker.littleEndian(Array(repeating: Int16(3_000), count: 960))
    for _ in 0..<10 { _ = detector.append(speech) }
    detector.reset()
    let silence = Data(repeating: 0, count: 1_920)
    for _ in 0..<25 { #expect(detector.append(silence) == nil) }
    #expect(!detector.isSpeaking)
}

@Test func longContinuousSpeechDoesNotSubmitATruncatedRequest() {
    var detector = HandsFreeAudio()
    let speech = PCMChunker.littleEndian(Array(repeating: Int16(3_000), count: 960))
    for _ in 0..<800 { #expect(detector.append(speech) == nil) }
    #expect(detector.tooLong)
    let silence = Data(repeating: 0, count: 1_920)
    for _ in 0..<20 { #expect(detector.append(silence) == nil) }
    #expect(!detector.tooLong)
}
