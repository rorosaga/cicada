import SwiftUI
import CicadaUI

/// G132 slice "bring-in" 4 (ruling 109; DR-33, DR-40, DR-85): another computer's memory, reviewed, then brought into
/// this one. Opened from that computer's Edit sheet (Settings > Devices). The computer closes its memory and sends it
/// first; the sheet shows counts and the page pairs, ticked where they are surely the same; nothing is written here
/// until "Bring It In". Closing the sheet before that lets the other computer open its memory again.
@MainActor
@Observable
final class BringInModel {
    enum Phase: Equatable {
        case planning(step: String?)
        case review(BringInReview)
        case applying
        /// `nil`: it came from a file, so no computer follows.
        case done(followed: Bool?)
        case failed(String)
    }

    let device: String
    /// Set when the memory came from a file (G279) and not from a paired computer.
    let file: String?
    let name: String
    /// Who sent it, when it is somebody else's pages.
    let sender: PagesSender?
    /// The earlier file of the same pages goes when this one comes in.
    var replaces = true
    var phase: Phase = .planning(step: nil)
    var ticked: Set<String> = []
    private let api: APIClient
    private var mergeId: String?
    private var begun = false

    init(device: String, name: String, api: APIClient = .shared) {
        self.device = device; self.file = nil; self.name = name; self.sender = nil; self.api = api
    }

    init(file: String, name: String, sender: PagesSender? = nil, api: APIClient = .shared) {
        self.device = ""; self.file = file; self.name = name; self.sender = sender; self.api = api
    }

    var title: String { file == nil ? Copy.BringIn.title(name) : Copy.MemoryFile.bringInTitle(name) }

    /// The sentence the server gave (`{code, detail}`), else the system's.
    static func sentence(_ error: Error) -> String {
        if case APIError.httpError(_, let body) = error,
           let json = try? JSONSerialization.jsonObject(with: Data(body.utf8)) as? [String: Any],
           let detail = json["detail"] as? String { return detail }
        return error.localizedDescription
    }

    private func follow(_ kind: String) async throws -> BringInJob {
        while true {
            let job = try await api.fetchBringInJob()
            if job.kind == kind, job.running != true {
                if job.state == "failed" { throw APIError.httpError(409, "{\"detail\": \(Self.quoted(job.detail))}") }
                return job
            }
            if kind == "plan" { phase = .planning(step: job.step) }
            try await Task.sleep(for: .milliseconds(1200))
        }
    }

    private static func quoted(_ text: String?) -> String {
        let data = try? JSONSerialization.data(withJSONObject: [text ?? "The bring-in stopped."])
        return data.flatMap { String(data: $0, encoding: .utf8) }.map { String($0.dropFirst().dropLast()) } ?? "\"\""
    }

    /// The first plan, once however often the sheet appears: a file is there for one plan only (G279).
    func begin() async {
        guard !begun, case .planning(step: nil) = phase else { return }
        begun = true
        await plan()
    }

    func plan() async {
        phase = .planning(step: nil)
        do {
            if let file { _ = try await api.planBringIn(file: file, from: sender) } else { _ = try await api.planBringIn(device: device) }
            let job = try await follow("plan")
            guard let id = job.result?.mergeId else { throw APIError.serverUnreachable }
            mergeId = id
            let review = try await api.fetchBringInReview(id: id)
            ticked = Set(review.pairs.filter(\.ticked).map(\.id))
            phase = .review(review)
        } catch {
            phase = .failed(Self.sentence(error))
        }
    }

    func apply() async {
        guard let mergeId, case .review(let review) = phase else { return }
        phase = .applying
        do {
            _ = try await api.applyBringIn(id: mergeId, ticks: BringInTicks.body(ticked, pairs: review.pairs),
                                              replacing: replaces ? review.received?.earlier?.mergeId : nil)
            let job = try await follow("apply")
            phase = .done(followed: file == nil ? job.result?.followed ?? false : nil)
        } catch {
            phase = .failed(Self.sentence(error))
        }
    }

    /// Closing before "Bring It In": the other computer opens its memory again. After that, closing only closes.
    func close() async {
        switch phase {
        case .review:
            if let mergeId { try? await api.cancelBringIn(id: mergeId) }
        case .planning:
            // Closed while it still reads: the plan ends on its own, and is then called off.
            if let job = try? await follow("plan"), let id = job.result?.mergeId { try? await api.cancelBringIn(id: id) }
        default:
            break
        }
    }
}

struct BringInSheet: View {
    @State var model: BringInModel
    let onClose: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(model.title)
                .font(CicadaTheme.headingFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .accessibilityAddTraits(.isHeader)
                .padding(CicadaTheme.spacingLG)
            SettingsDivider()
            content
                .padding(CicadaTheme.spacingLG)
            SettingsDivider()
            footer
        }
        .frame(width: CicadaTheme.scaled(520), alignment: .leading)
        .background(CicadaTheme.bgBase)
        // Only a fresh sheet asks the server; a sheet seeded with a phase (a render) draws it as it is.
        .task { await model.begin() }
        .interactiveDismissDisabled(model.phase == .applying)
    }

    @ViewBuilder private var content: some View {
        switch model.phase {
        case .planning(let step):
            waiting(Copy.BringIn.planning(step, name: model.name))
        case .applying:
            waiting(model.file == nil ? Copy.BringIn.applying(model.name) : Copy.MemoryFile.applying(model.name))
        case .review(let review):
            BringInReviewView(review: review, ticked: $model.ticked, replaces: $model.replaces)
        case .done(let followed):
            Text(followed.map { Copy.BringIn.done(model.name, followed: $0) } ?? Copy.MemoryFile.done)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
        case .failed(let detail):
            Text(Copy.BringIn.failed(detail))
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.danger)
                .textSelection(.enabled)
        }
    }

    private func waiting(_ text: String) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            ProgressView().controlSize(.small)
            Text(text)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textSecondary)
            Spacer(minLength: 0)
        }
        .frame(minHeight: CicadaTheme.scaled(44))
    }

    private var footer: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if case .review = model.phase, model.file == nil {
                Text(Copy.BringIn.after(model.name))
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            switch model.phase {
            case .done:
                PrimaryActionButton(title: Copy.BringIn.close, action: close)
                    .keyboardShortcut(.defaultAction)
                    .accessibilityIdentifier("bringIn.close")
            case .failed:
                NeutralButton(title: Copy.BringIn.cancel, size: .compact, shortcut: .cancelAction, action: close)
                // A file's plan can't be asked again: the file waited once, and went.
                if model.file == nil {
                    PrimaryActionButton(title: Copy.BringIn.tryAgain) { Task { await model.plan() } }
                        .accessibilityIdentifier("bringIn.tryAgain")
                }
            case .applying:
                EmptyView()
            default:
                NeutralButton(title: Copy.BringIn.cancel, size: .compact, shortcut: .cancelAction, action: close)
                PrimaryActionButton(title: Copy.BringIn.bringIn) { Task { await model.apply() } }
                    .keyboardShortcut(.defaultAction)
                    .disabled(!isReview)
                    .accessibilityIdentifier("bringIn.apply")
            }
        }
        .pillButtons()   // DR-85
        .padding(CicadaTheme.spacingLG)
        .frame(minHeight: CicadaTheme.scaled(56))
    }

    private var isReview: Bool { if case .review = model.phase { true } else { false } }

    private func close() {
        Task { await model.close() }
        onClose()
    }
}

/// Under the devices, right after a computer was paired that holds a memory of its own.
struct BringInOfferRow: View {
    let name: String
    let conversations: Int
    let action: () -> Void

    var body: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Text(Copy.BringIn.holds(name, conversations))
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textSecondary)
            Spacer(minLength: CicadaTheme.spacingSM)
            NeutralButton(title: Copy.BringIn.start, size: .compact, action: action)
                .accessibilityIdentifier("devices.offer.bringIn")
        }
        .padding(CicadaTheme.spacingMD)
    }
}

/// The review itself: counts, then the page pairs (ticked ones first, as the plan sorts them).
struct BringInReviewView: View {
    let review: BringInReview
    @Binding var ticked: Set<String>
    var replaces: Binding<Bool> = .constant(true)
    @State private var showsAll = false
    @State var comparing: String?

    static let shown = 8

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            VStack(spacing: 0) {
                if review.received == nil {
                    line(Copy.BringIn.conversationsLabel, Copy.BringIn.conversations(review))
                    SettingsDivider()
                }
                line(Copy.BringIn.newPagesLabel, Copy.BringIn.newPages(review.willBeNew(ticked)))
                if let carried = review.carried, !carried.isEmpty {
                    SettingsDivider()
                    line(Copy.BringIn.carriedLabel, Copy.BringIn.kinds(carried))
                }
                if !review.notCarried.isEmpty {
                    SettingsDivider()
                    line(Copy.BringIn.notCarriedLabel, Copy.BringIn.kinds(review.notCarried))
                }
                if review.deletes.deletedHere + review.deletes.deletedThereStillHere > 0 {
                    SettingsDivider()
                    line(Copy.BringIn.deletesLabel, Copy.BringIn.deletes(review))
                }
            }
            .settingsCardSurface()
            if let received = review.received {
                Text(Copy.Share.staysTheirs(received.from))
                    .font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let earlier = received.earlier {
                    Toggle(Copy.Share.replaces(received.from, earlier.at.flatMap { DayWords.day(Date(timeIntervalSince1970: $0), .long) }),
                           isOn: replaces)
                        .font(CicadaTheme.bodyFont)
                }
            }
            if !review.pairs.isEmpty {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(Copy.BringIn.same)
                        .font(CicadaTheme.font(size: 13, weight: .semibold))
                        .foregroundStyle(CicadaTheme.textPrimary)
                    Text(review.received == nil ? Copy.BringIn.sameHint : Copy.Share.sameHint)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                }
                .padding(.horizontal, CicadaTheme.spacingXS)
                ScrollView {
                    LazyVStack(spacing: 0) {
                        let pairs = showsAll ? review.pairs : Array(review.pairs.prefix(Self.shown))
                        ForEach(Array(pairs.enumerated()), id: \.element.id) { index, pair in
                            if index > 0 { SettingsDivider() }
                            pairRow(pair)
                            if comparing == pair.id { compared(pair) }
                        }
                        if !showsAll, review.pairs.count > Self.shown {
                            SettingsDivider()
                            TextButton(title: Copy.BringIn.more(review.pairs.count - Self.shown), inline: true) {
                                showsAll = true
                            }
                            .padding(CicadaTheme.spacingSM)
                        }
                    }
                }
                // As tall as its rows, up to a limit: a list asked only for a maximum was cut to one row and a half.
                .frame(height: CicadaTheme.scaled(comparing != nil ? 260 : min(260, CGFloat(min(review.pairs.count, Self.shown + 1)) * 37)))
                .settingsCardSurface()
            }
        }
    }

    private func line(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingMD) {
            Text(label)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textSecondary)
            Spacer(minLength: CicadaTheme.spacingSM)
            Text(value)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .multilineTextAlignment(.trailing)
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .padding(.vertical, CicadaTheme.spacingSM)
        .frame(minHeight: CicadaTheme.scaled(36))
        .accessibilityElement(children: .combine)
    }

    private func pairRow(_ pair: BringInReview.Pair) -> some View {
        HStack(spacing: 0) {
            pairToggle(pair)
            if pair.aSays != nil {
                TextButton(title: comparing == pair.id ? Copy.Share.hide : Copy.Share.compare, inline: true) {
                    comparing = comparing == pair.id ? nil : pair.id
                }
                .padding(.trailing, CicadaTheme.spacingMD)
            }
        }
    }

    /// What both pages say, side by side: theirs, then the person's.
    private func compared(_ pair: BringInReview.Pair) -> some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingLG) {
            says(Copy.Share.whose(review.received?.from ?? ""), pair.bSays ?? [])
            says(Copy.Share.yours, pair.aSays ?? [])
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .padding(.bottom, CicadaTheme.spacingSM)
    }

    private func says(_ title: String, _ lines: [String]) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            SectionLabel(title)
            ForEach(Array(lines.enumerated()), id: \.offset) { _, text in
                Text(DayWords.inText(text)).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
                    .lineLimit(3).fixedSize(horizontal: false, vertical: true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func pairToggle(_ pair: BringInReview.Pair) -> some View {
        Toggle(isOn: Binding(get: { ticked.contains(pair.id) },
                             set: { _ in ticked = BringInTicks.toggled(ticked, pair: pair, in: review.pairs) })) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Text(pair.bName).lineLimit(1)
                Image(systemName: "arrow.right")
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .accessibilityHidden(true)
                Text(pair.aName).lineLimit(1)
                Spacer(minLength: CicadaTheme.spacingSM)
                if let type = pair.type {
                    Text(type)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .font(CicadaTheme.bodyFont)
            .foregroundStyle(CicadaTheme.textPrimary)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .toggleStyle(.checkbox)
        .padding(.horizontal, CicadaTheme.spacingMD)
        .frame(minHeight: CicadaTheme.scaled(36))
        .accessibilityIdentifier("bringIn.pair.\(pair.b)")
    }
}

/// G132 bring-in (design 4): on the computer whose memory was brought in, its kept earlier memory once the undo window
/// is over: one row, one confirmed Remove (DR-40). Nothing is shown while the bring-in can still be undone.
struct KeptMemoryRow: View {
    var api: APIClient = .shared
    @State private var kept: [KeptMemory] = []
    @State private var confirming: KeptMemory?
    @State private var problem: String?

    var body: some View {
        VStack(spacing: 0) {
            ForEach(kept.filter(\.removable)) { memory in
                SettingsGroupCard {
                    HStack(spacing: CicadaTheme.spacingMD) {
                        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                            Text(Copy.BringIn.keptTitle(memory.into))
                                .font(CicadaTheme.bodyFont)
                                .foregroundStyle(CicadaTheme.textPrimary)
                            Text(problem ?? Copy.BringIn.keptDetail)
                                .font(CicadaTheme.captionFont)
                                .foregroundStyle(problem == nil ? CicadaTheme.textSecondary : CicadaTheme.danger)
                        }
                        Spacer(minLength: CicadaTheme.spacingSM)
                        NeutralButton(title: Copy.BringIn.keptRemove, size: .compact, danger: true) { confirming = memory }
                            .accessibilityIdentifier("devices.keptMemory.remove")
                    }
                    .padding(CicadaTheme.spacingMD)
                }
            }
        }
        .task { kept = (try? await api.fetchKeptMemories()) ?? [] }
        .confirmationDialog(Copy.BringIn.keptRemoveTitle,
                            isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } }),
                            titleVisibility: .visible) {
            Button(Copy.BringIn.remove, role: .destructive) {
                if let memory = confirming {
                    Task {
                        do {
                            try await api.removeKeptMemory(bank: memory.bank)
                            kept.removeAll { $0.bank == memory.bank }
                        } catch { problem = BringInModel.sentence(error) }
                    }
                }
                confirming = nil
            }
            Button(Copy.BringIn.cancel, role: .cancel) { confirming = nil }
        } message: {
            Text(Copy.BringIn.keptRemoveMessage)
        }
    }
}
