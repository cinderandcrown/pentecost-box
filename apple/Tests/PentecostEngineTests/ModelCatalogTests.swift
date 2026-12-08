import XCTest
@testable import PentecostEngine

final class ModelCatalogTests: XCTestCase {
    private func tempDir() -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("pbox-models-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    func testEveryStageHasOptionsAndOnlyCommercialLicenses() {
        for stage in ModelStage.allCases {
            XCTAssertFalse(ModelCatalog.options(for: stage).isEmpty, "\(stage) has no options")
        }
        XCTAssertTrue(ModelCatalog.all.allSatisfy(\.commercialUse))
        let banned = ["GPL", "AGPL", "non-commercial", "NonCommercial", "CC-BY-NC"]
        for option in ModelCatalog.all {
            for word in banned {
                XCTAssertFalse(option.license.contains(word), "\(option.id) license mentions \(word)")
            }
        }
        XCTAssertEqual(Set(ModelCatalog.all.map(\.id)).count, ModelCatalog.all.count, "ids must be unique")
    }

    func testDownloadedFilesArePinnedAndSafe() {
        let root = tempDir()
        var paths = Set<String>()
        for option in ModelCatalog.all where option.runner == .whisperServer || option.runner == .llamaServer {
            XCTAssertEqual(option.files.count, 1)
            for file in option.files {
                XCTAssertEqual(file.sha256.count, 64, option.id)
                XCTAssertTrue(file.sha256.allSatisfy { "0123456789abcdef".contains($0) }, option.id)
                XCTAssertGreaterThan(file.bytes, 10_000_000, option.id)
                XCTAssertTrue(file.url.hasPrefix("https://huggingface.co/"), option.id)
                XCTAssertTrue(file.url.hasSuffix(String(file.relativePath.split(separator: "/").last!)), option.id)
                XCTAssertNotNil(MacModelStack.fileURL(dataDirectory: root, relativePath: file.relativePath))
                XCTAssertTrue(paths.insert(file.relativePath).inserted, "two options share \(file.relativePath)")
            }
        }
        // The original three files keep their old paths, so existing downloads still count.
        for old in MacModelStack.requiredModels {
            XCTAssertTrue(ModelCatalog.all.contains { $0.files.first?.relativePath == old.relativePath && $0.files.first?.bytes == old.bytes }, old.id)
        }
    }

    func testRecommendationsByMemory() {
        let gb: UInt64 = 1_073_741_824
        XCTAssertEqual(ModelCatalog.recommended(memoryBytes: 8 * gb).speech, "whisper-small-q8")
        XCTAssertEqual(ModelCatalog.recommended(memoryBytes: 8 * gb).assistant, "assistant-off")
        XCTAssertEqual(ModelCatalog.recommended(memoryBytes: 16 * gb), MacModelStack.classicSelection)
        XCTAssertEqual(ModelCatalog.recommended(memoryBytes: 24 * gb).translation, "translategemma-4b-q8")
        XCTAssertEqual(ModelCatalog.recommended(memoryBytes: 64 * gb).translation, "translategemma-12b-q4km")
        for memory in [8, 16, 24, 32, 48, 64, 128] {
            let pick = ModelCatalog.recommended(memoryBytes: UInt64(memory) * gb)
            for stage in ModelStage.allCases {
                let option = try! XCTUnwrap(pick.option(for: stage))
                XCTAssertEqual(option.stage, stage)
                XCTAssertLessThanOrEqual(option.minimumMemoryGB, memory, "\(option.id) recommended on \(memory) GB")
            }
        }
    }

    func testSelectionPersistsAndRejectsWrongIDs() throws {
        let root = tempDir()
        let gb: UInt64 = 1_073_741_824
        var pick = ModelSelection.load(dataDirectory: root, memoryBytes: 16 * gb)
        XCTAssertEqual(pick, MacModelStack.classicSelection)
        pick.set("whisper-medium-q5", for: .speech)
        pick.set("qwen3-4b-q4km", for: .speech) // wrong stage, ignored
        pick.set("no-such-model", for: .voice)  // unknown, ignored
        pick.set("assistant-off", for: .assistant)
        try pick.save(dataDirectory: root)
        let loaded = ModelSelection.load(dataDirectory: root, memoryBytes: 8 * gb)
        XCTAssertEqual(loaded.speech, "whisper-medium-q5")
        XCTAssertEqual(loaded.assistant, "assistant-off")
        XCTAssertEqual(loaded.voice, "kokoro-82m")

        try #"{"speech":"bogus","translation":"apple-translation","assistant":"qwen3-0.6b-q8","voice":"voice-off"}"#
            .write(to: root.appendingPathComponent(ModelSelection.fileName), atomically: true, encoding: .utf8)
        let mixed = ModelSelection.load(dataDirectory: root, memoryBytes: 16 * gb)
        XCTAssertEqual(mixed.speech, "whisper-large-v3-turbo-q5")
        XCTAssertEqual(mixed.translation, "apple-translation")
        XCTAssertEqual(mixed.voice, "voice-off")
    }

    func testLegacyAppleEngineCarriesOver() {
        let pick = ModelSelection.load(dataDirectory: tempDir(), memoryBytes: 16 << 30, legacyEngine: "apple")
        XCTAssertEqual(pick.speech, "apple-speech")
        XCTAssertEqual(pick.translation, "apple-translation")
        XCTAssertEqual(pick.voice, "apple-voice")
    }

    func testStatusVerifyAndDelete() throws {
        let root = tempDir()
        let small = ModelOption(
            id: "test-small", stage: .speech, name: "t", detail: "", runner: .whisperServer,
            files: [ModelFile(url: "https://huggingface.co/x/y/resolve/main/t.bin", relativePath: "models/whisper/t.bin",
                              bytes: 5, sha256: "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824")],
            license: "MIT", licenseURL: "", commercialUse: true, minimumMemoryGB: 8)
        XCTAssertEqual(ModelStore.status(small, dataDirectory: root), .missing)
        let file = root.appendingPathComponent("models/whisper/t.bin")
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data("hel".utf8).write(to: file)
        XCTAssertEqual(ModelStore.status(small, dataDirectory: root), .partial)
        try Data("hello".utf8).write(to: file)
        XCTAssertEqual(ModelStore.status(small, dataDirectory: root), .installed)
        let hasher: (URL) throws -> String = { url in KokoroVoice.sha256Hex(try Data(contentsOf: url)) }
        XCTAssertTrue(try ModelStore.verify(small, dataDirectory: root, sha256: hasher))
        try Data("jello".utf8).write(to: file)
        XCTAssertFalse(try ModelStore.verify(small, dataDirectory: root, sha256: hasher))
        XCTAssertEqual(ModelStore.installedBytes(small, dataDirectory: root), 5)
        try ModelStore.delete(small, dataDirectory: root)
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
        XCTAssertEqual(ModelStore.status(ModelCatalog.option("apple-speech")!, dataDirectory: root), .builtIn)
        XCTAssertEqual(ModelStore.status(ModelCatalog.option("kokoro-82m")!, dataDirectory: root), .missing)
    }

    func testLaunchesFollowTheSelection() {
        let root = tempDir()
        var pick = MacModelStack.classicSelection
        XCTAssertEqual(MacModelStack.launches(dataDirectory: root, selection: pick).map(\.name), ["speech", "translator", "assistant"])
        XCTAssertEqual(MacModelStack.launches(dataDirectory: root), MacModelStack.launches(dataDirectory: root, selection: pick))
        pick.set("whisper-small-q8", for: .speech)
        pick.set("translategemma-12b-q4km", for: .translation)
        pick.set("assistant-off", for: .assistant)
        let launches = MacModelStack.launches(dataDirectory: root, selection: pick)
        XCTAssertEqual(launches.map(\.name), ["speech", "translator"])
        XCTAssertTrue(launches[0].arguments.contains { $0.hasSuffix("models/whisper/ggml-small-q8_0.bin") })
        XCTAssertTrue(launches[1].arguments.contains { $0.hasSuffix("models/mt/translategemma-12b-it.Q4_K_M.gguf") })
        XCTAssertTrue(launches.allSatisfy { $0.arguments.contains("127.0.0.1") })
        pick.useApple()
        pick.set("assistant-off", for: .assistant)
        XCTAssertTrue(MacModelStack.launches(dataDirectory: root, selection: pick).isEmpty)
    }

    func testBundledHelperDirectoryIsUsed() {
        let root = tempDir()
        let helpers = URL(fileURLWithPath: "/Applications/PentecostBoxNative.app/Contents/Helpers")
        HelperPrograms.directory = helpers
        defer { HelperPrograms.directory = nil }
        let launches = MacModelStack.launches(dataDirectory: root)
        XCTAssertEqual(launches.first?.executable, helpers.appendingPathComponent("whisper-server").path)
        XCTAssertEqual(launches.last?.executable, helpers.appendingPathComponent("llama-server").path)
        XCTAssertEqual(KokoroVoice.executable(root).path, helpers.appendingPathComponent("sherpa-onnx-offline-tts").path)
    }

    func testRuntimeReportsAndSwitchesModels() throws {
        let root = tempDir()
        let runtime = BoxRuntime(dataDirectory: root, webRoot: root)
        runtime.memoryBytes = 16 << 30
        let report = runtime.modelsReport()
        let stages = try XCTUnwrap(report["stages"] as? [[String: Any]])
        XCTAssertEqual(stages.map { $0["stage"] as? String }, ["speech", "translation", "assistant", "voice"])
        XCTAssertTrue(runtime.selectModel("whisper-base-q8", for: .speech))
        XCTAssertFalse(runtime.selectModel("whisper-base-q8", for: .voice))
        XCTAssertEqual(ModelSelection.load(dataDirectory: root, memoryBytes: 16 << 30).speech, "whisper-base-q8")
        var calls = 0
        runtime.platformBackends = { _ in calls += 1 }
        runtime.selectModel("voice-off", for: .voice)
        XCTAssertEqual(calls, 1)
        XCTAssertTrue(runtime.engine.speaker is SilentSpeaker)
    }
}
