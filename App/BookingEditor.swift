import SwiftUI
import SwiftData
import PhotosUI

struct BookingEditor: View {
    @Environment(\.modelContext) private var context
    @Environment(\.dismiss) private var dismiss
    private let booking: Booking?

    @State private var flow: Flow
    @State private var amount: String
    @State private var note: String
    @State private var date: Date
    @State private var receipts: [Receipt]
    @State private var photo: PhotosPickerItem?
    @State private var pickingFile = false
    @State private var loading = false
    @State private var problem: String?

    init(booking: Booking? = nil) {
        self.booking = booking
        _flow = State(initialValue: booking?.flow ?? .expense)
        _amount = State(initialValue: booking.map { Euro.input($0.cents) } ?? "")
        _note = State(initialValue: booking?.note ?? "")
        _date = State(initialValue: booking?.date ?? Date())
        _receipts = State(initialValue: booking?.receipts ?? [])
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker("Buchungsart", selection: $flow) {
                        ForEach(Flow.allCases) { Text($0.title).tag($0) }
                    }.pickerStyle(.segmented)
                    LabeledContent("Betrag in €") {
                        TextField("0,00", text: $amount)
                            .keyboardType(.decimalPad).multilineTextAlignment(.trailing)
                            .accessibilityLabel("Betrag in Euro")
                    }
                    if !amount.isEmpty && Euro.cents(amount) == nil {
                        Text("Gib einen positiven Betrag mit höchstens zwei Nachkommastellen ohne Tausendertrennzeichen ein.")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                    DatePicker("Datum", selection: $date, displayedComponents: .date)
                }
                Section("Beschreibung") {
                    TextField("Wofür war die Buchung?", text: $note, axis: .vertical)
                        .lineLimit(2...6)
                }
                Section("Belege") {
                    ForEach(receipts, id: \.uuid) { receipt in
                        HStack {
                            Label(receipt.name, systemImage: "paperclip")
                            Spacer()
                            Button(role: .destructive) {
                                receipts.removeAll { $0.uuid == receipt.uuid }
                            } label: { Image(systemName: "minus.circle") }
                            .buttonStyle(.borderless)
                            .accessibilityLabel("\(receipt.name) entfernen")
                        }
                    }
                    PhotosPicker(selection: $photo, matching: .images) {
                        Label("Foto auswählen", systemImage: "photo")
                    }
                    Button { pickingFile = true } label: {
                        Label("Bild oder PDF aus Dateien", systemImage: "folder")
                    }
                    if loading { ProgressView("Beleg wird geladen …") }
                }
            }
            .disabled(loading)
            .navigationTitle(booking == nil ? "Neue Buchung" : "Buchung bearbeiten")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Abbrechen") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Speichern", action: save)
                        .disabled(loading || Euro.cents(amount) == nil)
                }
            }
            .onChange(of: photo) { _, selected in
                guard let selected else { return }
                load { try await ImportedReceipt.photo(selected) }
            }
            .fileImporter(isPresented: $pickingFile, allowedContentTypes: [.image, .pdf]) { result in
                switch result {
                case .success(let url): load { try await ImportedReceipt.file(url) }
                case .failure(let error):
                    if (error as NSError).code != NSUserCancelledError { problem = error.localizedDescription }
                }
            }
            .alert("Buchung", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
                Button("OK") { problem = nil }
            } message: { Text(problem ?? "") }
        }
    }

    private func load(_ operation: @escaping () async throws -> ImportedReceipt) {
        loading = true
        Task { @MainActor in
            defer { loading = false; photo = nil }
            do {
                let item = try await operation()
                receipts.append(Receipt(name: item.name, fileExtension: item.suffix, contents: item.data))
            } catch { problem = error.localizedDescription }
        }
    }

    private func save() {
        guard let cents = Euro.cents(amount) else { return }
        let entry = booking ?? Booking(flow: flow, cents: cents, note: note, date: date)
        if booking == nil { context.insert(entry) }
        entry.kind = flow.rawValue
        entry.note = note.trimmingCharacters(in: .whitespacesAndNewlines)
        entry.cents = cents
        entry.date = date
        let kept = Set(receipts.map(\.uuid))
        let removed = entry.receipts.filter { !kept.contains($0.uuid) }
        for receipt in receipts where receipt.modelContext == nil { context.insert(receipt) }
        entry.receipts = receipts
        removed.forEach { context.delete($0) }
        do {
            try context.save()
            dismiss()
        } catch {
            context.rollback()
            problem = "Speichern fehlgeschlagen: \(error.localizedDescription)"
        }
    }
}
