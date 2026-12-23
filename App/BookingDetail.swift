import SwiftUI
import SwiftData
import QuickLook
import UIKit

struct BookingDetail: View {
    let booking: Booking
    @Environment(\.modelContext) private var context
    @Environment(\.dismiss) private var dismiss
    @State private var editing = false
    @State private var confirmingDelete = false
    @State private var preview: URL?
    @State private var previewDirectory: URL?
    @State private var problem: String?
    @State private var copied = false

    var body: some View {
        List {
            Section {
                Label(booking.flow.title, systemImage: booking.flow.symbol)
                Text(booking.signedAmount).font(.largeTitle.bold()).minimumScaleFactor(0.55)
                LabeledContent("Datum") { Text(booking.date, format: .dateTime.day().month(.wide).year()) }
            }
            if !booking.note.isEmpty {
                Section("Beschreibung") { Text(booking.note).textSelection(.enabled) }
            }
            Section("Belege") {
                if booking.receipts.isEmpty { Text("Keine Belege").foregroundStyle(.secondary) }
                ForEach(booking.receipts, id: \.uuid) { receipt in
                    Button { open(receipt) } label: {
                        Label(receipt.name, systemImage: receipt.fileExtension == "pdf" ? "doc.richtext" : "photo")
                    }
                }
            }
            Section("Buchungs-ID") {
                Text(booking.uuid.uuidString).font(.footnote.monospaced()).textSelection(.enabled)
                Button {
                    UIPasteboard.general.string = booking.uuid.uuidString
                    copied = true
                } label: {
                    Label(copied ? "ID kopiert" : "ID kopieren", systemImage: copied ? "checkmark" : "doc.on.doc")
                }
            }
            Button("Buchung löschen", role: .destructive) { confirmingDelete = true }
        }
        .navigationTitle("Buchung").navigationBarTitleDisplayMode(.inline)
        .toolbar { Button("Bearbeiten") { editing = true } }
        .sheet(isPresented: $editing) { BookingEditor(booking: booking) }
        .quickLookPreview($preview)
        .onChange(of: preview) { _, url in if url == nil { clearPreview() } }
        .onDisappear { if preview == nil { clearPreview() } }
        .confirmationDialog("Buchung mit allen Belegen löschen?", isPresented: $confirmingDelete, titleVisibility: .visible) {
            Button("Endgültig löschen", role: .destructive) {
                context.delete(booking)
                do { try context.save(); dismiss() }
                catch { context.rollback(); problem = error.localizedDescription }
            }
        }
        .alert("Aktion fehlgeschlagen", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK") { problem = nil }
        } message: { Text(problem ?? "") }
    }

    private func open(_ receipt: Receipt) {
        clearPreview()
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            previewDirectory = folder
            let url = folder.appendingPathComponent("Beleg").appendingPathExtension(receipt.fileExtension)
            try receipt.contents.write(to: url, options: [.atomic, .completeFileProtection])
            preview = url
        } catch {
            clearPreview()
            problem = error.localizedDescription
        }
    }

    private func clearPreview() {
        if let directory = previewDirectory { try? FileManager.default.removeItem(at: directory) }
        previewDirectory = nil
    }
}
