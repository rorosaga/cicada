import Foundation

/// Settings → Privacy & data → "What Cicada asks for online". A row's line says who is asked and what they get, and
/// nothing else: the services are named because this page is the disclosure (as `Copy.Scenery.disclosure` is).
extension Copy {
    public enum Outbound {
        public static let header = "What Cicada asks for online"
        public static let allTitle = "Everything below"
        public static let allDetail = "What you ask for yourself still works, like saving a link."
        public static let allOff = "Turn all off"

        public static let lookups = "Lookups during Sleep"
        public static let lookupsDetail = "Wikidata and web search get public names, arXiv and Crossref paper numbers, Open Library a book's number or its title and author. Saved pages and official sites are read. Accounts you connected still sync."
        public static let agent = "Cicada's own agent"
        public static let agentDetail = "After Sleep, your Claude plan gets a few open questions and what the agent reads for them. Web search gets a question's words."
        public static let feeds = "Feeds and calendars"
        public static let feedsDetail = "The feeds and calendar links you added are checked for anything new."
        public static let logos = "Logos and previews"
        public static let logosDetail = "Each site, YouTube, GitHub and Open Library get the address of the picture. DuckDuckGo gets a site's address when it has no logo."
        public static let people = "Photos of people"
        public static let peopleDetail = "Gravatar gets a scrambled form of your email. GitHub gets a username. Wikimedia is asked for public figures."
        public static let profiles = "Photos from social profiles"
        public static let profilesDetail = "unavatar.io gets the name in an X, Instagram or LinkedIn link, so it learns whose profile it is."
        public static let maps = "Maps"
        public static let mapsDetail = "Apple gets a public place's name when you open its page, and up to five others from your memory."
        public static let weather = "Study room weather"
        public static let weatherDetail = "Open-Meteo gets your time zone's main city while the room is open."
        public static let updates = "App updates"
        public static let updatesDetail = "GitHub is asked for a new version when Cicada opens and every six hours."
        public static let skills = "Skill updates"
        public static let skillsDetail = "GitHub is asked about the skills you installed when you open Skills."

        /// A switch the setup holds off (an environment variable), in words; the docs page beside it says where.
        public static let fixed = "Cicada's setup on this Mac keeps this off."
        public static let offWithPeople = "Off with Photos of people."

        public static let usage = "Usage ledger"
        public static let usageDetail = "Counts of what Cicada did, never your words. It stays on this Mac."
    }
}
