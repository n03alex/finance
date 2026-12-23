import SwiftUI
import SwiftData

@main
struct FinanceApp: App {
    private let storage = Result { try ModelContainer(for: Booking.self, Receipt.self) }

    var body: some Scene {
        WindowGroup {
            switch storage {
            case .success(let container):
                Overview()
                    .modelContainer(container)
                    .environment(\.locale, Euro.locale)
                    .tint(.ledgerGreen)
            case .failure(let error):
                ContentUnavailableView("Speicher nicht verfügbar",
                                       systemImage: "externaldrive.badge.exclamationmark",
                                       description: Text(error.localizedDescription))
            }
        }
    }
}

extension Color {
    static let ledgerGreen = Color(red: 0.06, green: 0.44, blue: 0.33)
}

struct Overview: View {
    @Query(sort: \Booking.date, order: .reverse) private var bookings: [Booking]
    @State private var adding = false

    private func total(_ flow: Flow) -> Decimal {
        bookings.lazy.filter { $0.flow == flow }.reduce(Decimal.zero) { $0 + Decimal($1.cents) }
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    VStack(alignment: .leading, spacing: 10) {
                        Label("Saldo", systemImage: "wallet.pass")
                            .font(.subheadline)
                        Text(Euro.display(total(.income) - total(.expense)))
                            .font(.system(.largeTitle, design: .rounded, weight: .bold))
                            .minimumScaleFactor(0.55)
                        Divider().overlay(.white.opacity(0.4))
                        ViewThatFits(in: .horizontal) {
                            HStack { subtotal("Einnahmen", .income); Spacer(); subtotal("Ausgaben", .expense) }
                            VStack(alignment: .leading) { subtotal("Einnahmen", .income); subtotal("Ausgaben", .expense) }
                        }
                    }
                    .foregroundStyle(.white)
                    .padding(.vertical, 10)
                    .listRowBackground(Color.ledgerGreen)
                }
                Section("Buchungen") {
                    if bookings.isEmpty {
                        ContentUnavailableView {
                            Label("Noch keine Buchungen", systemImage: "tray")
                        } description: {
                            Text("Erfasse eine Einnahme oder Ausgabe, um deinen Saldo zu sehen.")
                        } actions: {
                            Button("Erste Buchung erfassen") { adding = true }
                        }
                    }
                    ForEach(bookings) { booking in
                        NavigationLink {
                            BookingDetail(booking: booking)
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: booking.flow.symbol)
                                    .foregroundStyle(booking.flow == .income ? Color.ledgerGreen : Color.primary)
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(booking.note.isEmpty ? booking.flow.title : booking.note).lineLimit(2)
                                    Text(booking.date, format: .dateTime.day().month(.abbreviated).year())
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                                Spacer()
                                Text(booking.signedAmount).font(.subheadline.weight(.semibold))
                                    .monospacedDigit()
                            }
                        }
                    }
                }
            }
            .navigationTitle("Meine Finanzen")
            .toolbar {
                Button { adding = true } label: { Label("Buchung hinzufügen", systemImage: "plus") }
            }
            .sheet(isPresented: $adding) { BookingEditor() }
        }
    }

    private func subtotal(_ title: String, _ flow: Flow) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).font(.caption)
            Text(Euro.display(total(flow))).font(.headline).monospacedDigit()
        }
    }
}
