import { LANGUAGES, LanguageCode } from "../../types/voice";

interface LanguagePickerProps {
  selectedLanguage: LanguageCode | null;
  disabled?: boolean;
  onSelect: (language: LanguageCode) => void;
}

export function LanguagePicker({
  selectedLanguage,
  disabled = false,
  onSelect,
}: LanguagePickerProps) {
  return (
    <fieldset className="language-picker" disabled={disabled}>
      <legend>Choose your language</legend>
      <div className="language-options" role="radiogroup" aria-label="Languages">
        {LANGUAGES.map((item) => (
          <button
            key={item.code}
            type="button"
            role="radio"
            aria-checked={selectedLanguage === item.code}
            aria-label={`${item.label} (${item.code})`}
            data-language-code={item.code}
            className={`language-option${selectedLanguage === item.code ? " selected" : ""}`}
            onClick={() => onSelect(item.code)}
          >
            <span className="language-option-label">{item.label}</span>
          </button>
        ))}
      </div>
    </fieldset>
  );
}
