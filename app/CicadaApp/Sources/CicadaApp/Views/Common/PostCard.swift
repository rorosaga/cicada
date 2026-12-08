import AppKit
import SwiftUI
import CicadaUI

/// G249 (owner 2026-11-30) — "it should look more like the layout of an actual linkedin post with the button that takes
/// you to that post. Same with x and other sources. the UI should resemble a bit a standardized post layout".
///
/// One card for every saved post; what differs by site is one table (`PostPlatform`). In order:
/// 1. **Why you saved it** (owner, via the coordinator 2026-11-30): the person's reason first, in a box set as a quote,
///    before the post itself — their words, so the quote face and a rule, never the accent (DR-5);
/// 2. the post: the author's initial in a circle (no avatar is stored for any site), their name, the site's real mark
///    and the post's own day; what a feed showed above the post ("… likes this"), quiet; the words with their line
///    breaks, folded under "See more"; the picture Cicada already stores, or for a walled site a quiet line that its
///    pictures and video stay there (DR-37: said in words, never an empty box);
/// 3. **Open post**, the one filled button — or, while the save holds a placeholder address, the words "Link coming
///    after your saved list is read" and no button that would open a fake link;
/// 4. a quiet footer with the save's own facts (when, which folder), never as the body.
/// notch_posts' `unsavedAt` is a `Tag` in the post's head line.
struct PostCard: View {
    let post: EpisodePost
    var unsavedAt: String? = nil
    /// The Reader's column inset, so the card lines up with the header above it.
    var inset: CGFloat = 28

    @State private var expanded = false
    @Environment(\.openURL) private var openURL

    private var platform: PostPlatform { PostPlatform.of(post.platform) }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            if post.reason != nil || post.note != nil { reasonBox }
            if let line = post.look?.message {
                Text(line)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if platform.isPicture { pictureBody } else { postBody }
            actions
            let footer = PostCardText.footer(post)
            if !footer.isEmpty {
                Text(footer)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.horizontal, CicadaTheme.scaled(inset))
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    // MARK: Why it was saved

    private var reasonBox: some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
            CicadaTheme.shape(1)
                .fill(CicadaTheme.textTertiary)
                .frame(width: 2)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
                SectionLabel(post.reasonInherited ? Copy.PostCard.folderReasonLabel : Copy.PostCard.reasonLabel)
                if let reason = post.reason {
                    Text(reason)
                        .font(CicadaTheme.quoteFont(size: 15).italic())
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                }
                if let note = post.note {
                    Text(note)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                }
            }
        }
        .padding(CicadaTheme.spacingMD)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(CicadaTheme.shape(CicadaTheme.cornerRadius).fill(CicadaTheme.bgSelected.opacity(0.6)))
        .accessibilityElement(children: .combine)
    }

    // MARK: The post

    private var postBody: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            head
            if !post.context.isEmpty {
                Text(post.context.joined(separator: " · "))
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let title = post.title {
                Text(title)
                    .font(CicadaTheme.font(size: 15, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !post.text.isEmpty { words }
            media
        }
        .padding(CicadaTheme.spacingMD)
        .frame(maxWidth: .infinity, alignment: .leading)
        .softCard(shape: .block, inset: .none)
    }

    // MARK: A saved picture

    /// The picture whole (never cropped: a screenshot is read top to bottom), then the words read from it, folded.
    private var pictureBody: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            if StoredPreviewPath.loads(post.preview) {
                StoredPreview(path: post.preview, contentMode: .fit) { CicadaTheme.bgSelected }
                    .frame(maxWidth: .infinity, maxHeight: CicadaTheme.scaled(480))
                    .clipShape(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
                    .accessibilityLabel(Text(Copy.PostCard.savedPictureLabel))
            }
            if !post.text.isEmpty {
                SectionLabel(Copy.PostCard.pictureWordsLabel)
                words
            }
        }
        .padding(CicadaTheme.spacingMD)
        .frame(maxWidth: .infinity, alignment: .leading)
        .softCard(shape: .block, inset: .none)
    }

    private var head: some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingSM) {
            ZStack {
                Circle().fill(CicadaTheme.bgSelected)
                Text(PostCardText.initial(post, platform: platform))
                    .font(CicadaTheme.font(size: 15, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textSecondary)
            }
            .frame(width: CicadaTheme.scaled(36), height: CicadaTheme.scaled(36))
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(post.author ?? (platform.name.isEmpty ? (post.site ?? Copy.PostCard.savedPage) : platform.name))
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                let when = PostCardText.postedDay(post.posted)
                let sub = [post.author == nil ? nil : (platform.name.isEmpty ? post.site : platform.name), when]
                    .compactMap { $0 }.joined(separator: " · ")
                if !sub.isEmpty {
                    Text(sub)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(1)
                }
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            if let unsaved = PostCardText.unsaved(unsavedAt) {
                Tag(text: unsaved)
                    .help(Copy.PostCard.unsavedHelp(platform.name))
            }
            if let site = post.platform, SavedLinkMarkModel.applies(site: site) {
                SiteIcon(site: site, label: platform.name.isEmpty ? site : platform.name, size: .row)
                    .accessibilityHidden(true)
            }
        }
    }

    private var words: some View {
        let folds = PostCardText.folds(post.text)
        return VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
            Text(post.text)
                .font(CicadaTheme.detailBodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineSpacing(CicadaTheme.scaled(3))
                .lineLimit(folds && !expanded ? PostCardText.collapsedLines : nil)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
            if folds {
                TextButton(title: expanded ? Copy.PostCard.seeLess : Copy.PostCard.seeMore, inline: true,
                           flushLeading: true) {
                    Instant.run { expanded.toggle() }
                }
            }
        }
    }

    @ViewBuilder
    private var media: some View {
        if StoredPreviewPath.loads(post.preview) {
            StoredPreview(path: post.preview) { Color.clear }
                .frame(maxWidth: .infinity)
                .frame(height: CicadaTheme.scaled(220))
                .clipShape(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
                .accessibilityLabel(Text(Copy.PostCard.pictureLabel))
        } else if platform.walled {
            HStack(spacing: CicadaTheme.scaled(6)) {
                Image(systemName: "photo.on.rectangle")
                    .font(CicadaTheme.captionFont)
                    .accessibilityHidden(true)
                Text(Copy.PostCard.mediaStaysOn(platform.name))
                    .font(CicadaTheme.captionFont)
            }
            .foregroundStyle(CicadaTheme.textTertiary)
            .padding(.top, CicadaTheme.scaled(2))
        }
    }

    // MARK: Open post

    @ViewBuilder
    private var actions: some View {
        if let url = PostCardText.openURL(post) {
            PrimaryActionButton(title: platform.openTitle, systemImage: "arrow.up.right",
                                help: url.absoluteString) {
                openURL(url)
            }
        } else if post.placeholder {
            HStack(spacing: CicadaTheme.spacingSM) {
                NeutralButton(title: platform.openTitle, systemImage: "arrow.up.right", size: .compact,
                              isDisabled: true, disabledHelp: Copy.PostCard.linkComing) {}
                    .pillButtons()   // DR-85: the same button, before its link arrives
                Text(Copy.PostCard.linkComing)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// The compact form on a queue row (`EpisodeCard`): who posted it and a few of its words, with the stored picture
/// beside them when there is one.
struct PostCardCompact: View {
    let brief: EpisodePostBrief
    let title: String?
    var faded = false

    var body: some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
                if let author = brief.author {
                    Text(author)
                        .font(CicadaTheme.rowFont)
                        .foregroundStyle(faded ? CicadaTheme.textSecondary : CicadaTheme.textPrimary)
                        .lineLimit(1)
                }
                if let excerpt = brief.excerpt ?? title {
                    Text(excerpt)
                        .font(CicadaTheme.bodyFont)
                        .foregroundStyle(brief.author == nil && !faded ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if StoredPreviewPath.loads(brief.preview) {
                StoredPreview(path: brief.preview) { CicadaTheme.bgSelected }
                    .frame(width: CicadaTheme.scaled(64), height: CicadaTheme.scaled(64))
                    .clipShape(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
                    .accessibilityHidden(true)
            }
        }
    }
}
