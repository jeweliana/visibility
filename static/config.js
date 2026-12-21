// Where the rating form sends its answers: a Google Form, whose answers
// land in a Google Sheet.
//
// To switch ratings on, fill these in from your Google Form (CLAUDE.md
// has the steps). Each "entry.NUMBER" is Google's name for one question
// on the form. Until `action` is filled in, the page says ratings aren't
// switched on yet instead of pretending to save.
const RATING_FORM = {
  // Looks like "https://docs.google.com/forms/d/e/LONG-ID/formResponse".
  action: "",

  // Our field name -> the form question's entry number.
  fields: {
    spot_id: "",
    observed_at: "",
    sky: "",
    wave_min_ft: "",
    wave_max_ft: "",
    visibility_score: "",
    visibility_ft: "",
    prediction_rating: "",
    shown_score: "",
    shown_score_time: "",
  },
};
