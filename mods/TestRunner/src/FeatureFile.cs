namespace TestRunner
{
    public readonly record struct Scenario(string Feature, string Name, List<string> Steps);

    /// Reads the part of Gherkin we need: Feature, Background, Scenario, Scenario Outline with Examples.
    public static class FeatureFile
    {
        private static readonly string[] StepWords = { "Given ", "When ", "Then ", "And ", "But " };

        public static List<Scenario> Parse(string file, IEnumerable<string> lines)
        {
            var scenarios = new List<Scenario>();
            var background = new List<string>();
            string feature = null;
            string name = null;
            List<string> steps = null;
            List<string> header = null;
            bool inExamples = false;
            int number = 0;

            void Finish()
            {
                if (inExamples && header == null) throw new FormatException($"{file}: '{name}' has no examples");
                if (name != null && !inExamples) scenarios.Add(new Scenario(feature, name, background.Concat(steps).ToList()));
                name = null;
                header = null;
                inExamples = false;
            }

            foreach (string raw in lines)
            {
                number++;
                string line = raw.Trim();
                if (line.Length == 0 || line.StartsWith('#')) continue;

                if (After(line, "Feature:") is string title) feature = title;
                else if (After(line, "Background:") != null)
                {
                    Finish();
                    steps = background;
                }
                else if ((After(line, "Scenario Outline:") ?? After(line, "Scenario:")) is string scenario)
                {
                    Finish();
                    name = scenario;
                    steps = new List<string>();
                }
                else if (After(line, "Examples:") != null) inExamples = true;
                else if (inExamples && line.StartsWith('|'))
                {
                    List<string> cells = line.Trim('|').Split('|').Select(c => c.Trim()).ToList();
                    if (header == null)
                    {
                        header = cells;
                        continue;
                    }
                    if (cells.Count != header.Count) throw new FormatException($"{file}:{number}: wrong number of cells");
                    List<string> columns = header;
                    string Fill(string text)
                    {
                        for (int i = 0; i < cells.Count; i++) text = text.Replace($"<{columns[i]}>", cells[i]);
                        return text;
                    }
                    scenarios.Add(new Scenario(feature, Fill(name), background.Concat(steps).Select(Fill).ToList()));
                }
                else if (steps != null && StepWords.Any(w => line.StartsWith(w))) steps.Add(line);
                // Free text is allowed only as the description under "Feature:".
                else if (steps != null) throw new FormatException($"{file}:{number}: not understood: {line}");
            }
            Finish();
            return scenarios;
        }

        private static string After(string line, string keyword)
            => line.StartsWith(keyword) ? line[keyword.Length..].Trim() : null;
    }
}
