const TOTAL_STEPS = 6;
const STEP_TITLES = ["Your name", "The basics", "About you", "Interests", "Personal photos", "Profile photos"];
const STOCK_PHOTOS = Array.from({ length: 12 }, (_, i) => `/stock/personality-${String(i + 1).padStart(2, "0")}.jpg`);
const PERSONAL_VISIBILITY = [
  ["public", "Public"],
  ["matches_only", "Matches Only"],
  ["blurred", "Blurred"],
];
const HERITAGE_OPTIONS = [
  ["muslim_heritage", "Muslim heritage"],
  ["christian_heritage", "Christian heritage"],
  ["other_heritage", "Other / Mixed"],
  ["prefer_not_to_say", "Prefer not to say"],
];
const CITIES = ["Amman", "Irbid", "Zarqa", "Jerash", "Aqaba", "Madaba", "Salt", "Karak", "Other"];
const INTENTS = [
  ["friends_first", "Friends first"],
  ["serious", "Serious relationship"],
  ["genuine_marriage", "Genuine marriage"],
  ["lavender_marriage", "Lavender / cover"],
  ["casual", "Casual / Hookup"],
];
const SMOKER = [
  ["never", "Never"],
  ["vape_only", "Vape only"],
  ["socially", "Socially"],
  ["regularly", "Regularly"],
  ["heavily", "Heavily"],
];
const DRINKER = [
  ["never", "Never"],
  ["rarely", "Rarely"],
  ["social", "Social / events"],
  ["weekends", "Weekends"],
  ["often", "Often"],
];
const PETS = [
  ["none", "None"],
  ["cat", "Cat"],
  ["dog", "Dog"],
  ["bird", "Bird"],
  ["fish", "Fish"],
  ["other", "Other"],
];
const INTERESTS_MIN = 0;
const INTERESTS_MAX = 20;
const INTERESTS = [
  // Food & Drink (Date Catalysts)
  ["☕", "Specialty coffee"],
  ["🍵", "Matcha & tea"],
  ["🧋", "Bubble tea"],
  ["🥐", "Brunch & bakeries"],
  ["🥙", "Shawarma rankings"],
  ["🍜", "Street food hunts"],
  ["🌮", "Trying new spots"],
  ["🍳", "Home cooking"],
  ["🧁", "Baking"],
  ["🍖", "BBQ & grilling"],
  ["🌶️", "Spicy food"],
  ["🥞", "Late-night diners"],
  ["🍷", "Wine & cocktails"],
  ["🍣", "Sushi runs"],

  // Going Out & Culture
  ["🌙", "Night drives"],
  ["🌅", "Sunrise & sunset spots"],
  ["🧺", "Picnics"],
  ["🎧", "Live music"],
  ["🎛️", "Electronic & DJs"],
  ["🪩", "Raves & festivals"],
  ["🎤", "Live comedy & open mics"],
  ["🎭", "Theatre & musicals"],
  ["🖼️", "Museums & galleries"],
  ["🕌", "Architecture"],
  ["🎬", "Cinema & film"],
  ["🎌", "Anime & manga"],
  ["💃", "Dancing"],
  ["🎶", "Karaoke"],

  // Active & Outdoors
  ["🎾", "Padel"],
  ["🏓", "Table tennis"],
  ["⚽", "Football"],
  ["🏋️", "Gym & lifting"],
  ["🥊", "Boxing & martial arts"],
  ["🏃", "Running"],
  ["🚴", "Cycling"],
  ["🧗", "Bouldering & climbing"],
  ["🏊", "Swimming"],
  ["🧘", "Yoga & pilates"],
  ["🏔️", "Hiking"],
  ["🏕️", "Camping"],
  ["🌌", "Stargazing"],
  ["🏖️", "Beach days"],

  // Gaming & Nerd Culture
  ["🎮", "Video games"],
  ["♟️", "Chess"],
  ["🎲", "Backgammon & board games"],
  ["🃏", "Card games"],
  ["🧩", "Puzzles & escape rooms"],
  ["💻", "Side projects & tech"],
  ["🛰️", "Space & sci-fi"],
  ["🧠", "Philosophy"],
  ["📜", "History deep-dives"],
  ["🧿", "Mythology & folklore"],
  ["🔮", "Astrology & tarot"],

  // Creative & Arts
  ["📚", "Reading"],
  ["✍️", "Writing & poetry"],
  ["📸", "Photography"],
  ["🎨", "Drawing & painting"],
  ["🎸", "Playing an instrument"],
  ["🎵", "Playlist curating"],
  ["🏺", "Pottery & crafts"],
  ["🛍️", "Flea markets & thrifting"],
  ["🛠️", "DIY & building things"],

  // Travel & Exploration
  ["✈️", "Travel"],
  ["🎒", "Solo travel"],
  ["🚗", "Road trips"],
  ["🏍️", "Motorcycles"],
  ["🏎️", "Car culture"],

  // Pets & Nature
  ["🐈", "Cat person"],
  ["🐕", "Dog person"],
  ["🪴", "Plant parent"],

  // Lifestyle, Social & Causes
  ["🎙️", "Podcasts"],
  ["🗣️", "Learning languages"],
  ["📈", "Investing & startups"],
  ["🧴", "Skincare"],
  ["🎱", "Billiards & darts"],
  ["🎳", "Bowling"],
  ["🫶", "Volunteering"],
  ["🌍", "Social & climate impact"],
  ["🏳️‍🌈", "Queer culture"]
];

const INTEREST_ITEMS = (() => {
  const seen = new Set();
  const out = [];
  for (const [emoji, label] of INTERESTS) {
    const key = label.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ emoji, label, value: `${emoji} ${label}` });
  }
  return out;
})();
