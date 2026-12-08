import AppKit
import PentecostEngine
import SwiftUI

/// The Models window: pick a model for each stage, see sizes and status, and download, check, or delete files.
struct ModelsView: View {
    @ObservedObject var manager = ModelManager.shared

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            header
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    ForEach(ModelStage.allCases, id: \.self) { stage in
                        GroupBox {
                            VStack(alignment: .leading, spacing: 8) {
                                ForEach(ModelCatalog.options(for: stage)) { option in
                                    ModelRow(option: option, manager: manager)
                                    if option.id != ModelCatalog.options(for: stage).last?.id { Divider() }
                                }
                            }
                            .padding(6)
                        } label: {
                            Text(stage.title).font(.headline)
                        }
                    }
                }
                .padding(.vertical, 4)
            }
            footer
        }
        .padding(16)
        .frame(minWidth: 680, idealWidth: 720, minHeight: 560, idealHeight: 720)
        .onAppear { manager.reload() }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Models").font(.title2).bold()
            Text("This Mac has \(manager.memoryGB) GB of memory. The recommended picks are marked. Models download once and then work offline.")
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Button("Use Recommended") { manager.useRecommended() }
                    .disabled(manager.selection == manager.recommended)
                Button(downloadTitle) { manager.downloadSelected() }
                    .disabled(manager.missingSelected.isEmpty)
                    .keyboardShortcut(.defaultAction)
                Spacer()
                Text(manager.menuSummary).font(.callout).foregroundStyle(.secondary)
            }
        }
    }

    private var downloadTitle: String {
        let missing = manager.missingSelected
        if missing.isEmpty { return "Selected Models Are Ready" }
        let bytes = missing.reduce(Int64(0)) { $0 + $1.downloadBytes }
        return "Download Selected (\(ModelManager.size(bytes)))"
    }

    private var footer: some View {
        HStack {
            Text("On disk: \(ModelManager.size(manager.diskUsed)). Free: \(ModelManager.size(manager.freeDisk)).")
                .font(.caption)
                .foregroundStyle(.secondary)
            Spacer()
            Button("Show Model Folder") {
                try? FileManager.default.createDirectory(at: AppPaths.modelsDir, withIntermediateDirectories: true)
                NSWorkspace.shared.open(AppPaths.modelsDir)
            }
        }
    }
}

struct ModelRow: View {
    let option: ModelOption
    @ObservedObject var manager: ModelManager

    private var selected: Bool { manager.selection.id(for: option.stage) == option.id }
    private var recommended: Bool { manager.recommended.id(for: option.stage) == option.id }
    private var status: ModelStore.Status { manager.status(option) }

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Button {
                manager.select(option)
            } label: {
                Image(systemName: selected ? "largecircle.fill.circle" : "circle")
                    .imageScale(.large)
                    .foregroundStyle(selected ? PBoxColor.flameOrange : Color.secondary)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(selected ? "\(option.name), selected" : "Use \(option.name)")

            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(option.name).fontWeight(.semibold)
                    if recommended {
                        Text("Recommended")
                            .font(.caption2).bold()
                            .padding(.horizontal, 6).padding(.vertical, 1)
                            .background(Capsule().fill(PBoxColor.gold.opacity(0.25)))
                    }
                    if option.minimumMemoryGB > manager.memoryGB {
                        Text("Needs \(option.minimumMemoryGB) GB memory")
                            .font(.caption2)
                            .foregroundStyle(PBoxColor.flameOrange)
                    }
                }
                Text(option.detail).font(.caption).foregroundStyle(.secondary)
                HStack(spacing: 6) {
                    if option.needsDownload {
                        Text("Download \(ModelManager.size(option.downloadBytes))")
                    } else {
                        Text("No download")
                    }
                    if !option.license.isEmpty {
                        Text("·")
                        if let url = URL(string: option.licenseURL), !option.licenseURL.isEmpty {
                            Link(option.license, destination: url).lineLimit(1)
                        } else {
                            Text(option.license).lineLimit(1)
                        }
                    }
                }
                .font(.caption2)
                .foregroundStyle(.secondary)
            }

            Spacer(minLength: 8)

            VStack(alignment: .trailing, spacing: 4) {
                statusView
                if option.needsDownload { actions }
            }
            .frame(minWidth: 170, alignment: .trailing)
        }
        .contentShape(Rectangle())
    }

    @ViewBuilder private var statusView: some View {
        switch manager.jobs[option.id] {
        case .downloading(let fraction)?:
            ProgressView(value: fraction) { Text("Downloading \(Int(fraction * 100))%").font(.caption) }
                .frame(width: 160)
        case .verifying?:
            Label("Checking SHA-256...", systemImage: "hourglass").font(.caption)
        case .unpacking?:
            Label("Unpacking...", systemImage: "shippingbox").font(.caption)
        case .failed(let why)?:
            Text(why).font(.caption).foregroundStyle(PBoxColor.flameOrange).multilineTextAlignment(.trailing)
                .frame(maxWidth: 220, alignment: .trailing)
        case .checked(let ok)?:
            Label(ok ? "Checked: matches" : "Check failed. Delete and download again.",
                  systemImage: ok ? "checkmark.seal" : "exclamationmark.triangle")
                .font(.caption)
                .foregroundStyle(ok ? Color.green : PBoxColor.flameOrange)
        case nil:
            switch status {
            case .builtIn: Label("Built in", systemImage: "apple.logo").font(.caption).foregroundStyle(.secondary)
            case .installed: Label("Downloaded", systemImage: "checkmark.circle.fill").font(.caption).foregroundStyle(.green)
            case .partial: Label("Incomplete", systemImage: "exclamationmark.circle").font(.caption).foregroundStyle(PBoxColor.flameOrange)
            case .missing: Label("Not downloaded", systemImage: "arrow.down.circle").font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    @ViewBuilder private var actions: some View {
        HStack(spacing: 6) {
            if manager.isBusy(option) {
                if case .downloading? = manager.jobs[option.id] {
                    Button("Cancel") { manager.cancel(option) }.controlSize(.small)
                }
            } else {
                switch status {
                case .installed:
                    Button("Check") { manager.verify(option) }.controlSize(.small)
                    Button("Delete", role: .destructive) { manager.delete(option) }.controlSize(.small)
                case .partial:
                    Button("Download") { manager.download(option) }.controlSize(.small)
                    Button("Delete", role: .destructive) { manager.delete(option) }.controlSize(.small)
                case .missing:
                    Button("Download") { manager.download(option) }.controlSize(.small)
                case .builtIn:
                    EmptyView()
                }
            }
        }
    }
}
