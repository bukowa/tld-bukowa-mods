using System.Collections;
using System.Reflection;
using System.Text.Json;
using Il2Cpp;
using MelonLoader;
using UnityEngine;

namespace TestRunner
{
    /// One test run: loads *.Tests.dll and *.feature from a folder, plays every scenario and writes report.txt.
    internal sealed class Run
    {
        private const float StepTimeout = 300f;
        private const int SteadyFrames = 120;
        private const string RestartStep = "I save and restart the game";

        /// Written before a restart; run-tests.ps1 starts the game again when it finds the file.
        private sealed class Progress
        {
            public int Scenario { get; set; }
            public int Step { get; set; }
            public int Passed { get; set; }
            public int Failed { get; set; }
            public bool Ok { get; set; }
            public Dictionary<string, string> State { get; set; }
        }

        private readonly string directory;
        private readonly string reportPath;
        private readonly MelonLogger.Instance log;
        private readonly IEnumerator main;
        private readonly string progressPath;
        private int passed, failed;
        private bool restarting;

        public Run(string directory, MelonLogger.Instance log)
        {
            this.directory = directory;
            this.log = log;
            reportPath = Path.Combine(directory, "report.txt");
            progressPath = Path.Combine(directory, "restart.json");
            main = PlayAll();
        }

        /// Called every frame; false when the run is over.
        public bool Advance()
        {
            try
            {
                if (main.MoveNext()) return true;
            }
            catch (Exception e)
            {
                failed++;
                Report($"ERROR {e}");
            }
            if (restarting) return false;
            Report($"RESULT passed {passed}, failed {failed}");
            return false;
        }

        private IEnumerator PlayAll()
        {
            var library = new StepLibrary();
            // The tests refer to mods that MelonLoader has already loaded.
            AppDomain.CurrentDomain.AssemblyResolve += (_, request) => AppDomain.CurrentDomain.GetAssemblies()
                .FirstOrDefault(a => a.GetName().Name == new AssemblyName(request.Name).Name);
            foreach (string file in Directory.GetFiles(directory, "*.Tests.dll")) library.Add(Assembly.LoadFrom(file));

            var scenarios = new List<Scenario>();
            foreach (string file in Directory.GetFiles(directory, "*.feature").OrderBy(f => f))
                scenarios.AddRange(FeatureFile.Parse(Path.GetFileName(file), File.ReadAllLines(file)));
            if (scenarios.Count == 0) throw new InvalidOperationException("no scenarios found");

            // Spelling mistakes should show up before the long part starts.
            foreach (string step in scenarios.SelectMany(s => s.Steps))
                if (!IsRestart(step)) library.Bind(step);

            Progress progress = null;
            if (File.Exists(progressPath))
            {
                progress = JsonSerializer.Deserialize<Progress>(File.ReadAllText(progressPath));
                File.Delete(progressPath);
                passed = progress.Passed;
                failed = progress.Failed;
            }

            float started = Time.realtimeSinceStartup;
            for (int steady = 0; steady < SteadyFrames; steady = IsInGame() ? steady + 1 : 0)
            {
                if (Time.realtimeSinceStartup - started > StepTimeout) throw new TimeoutException("the save did not load");
                yield return null;
            }

            Report($"Screen: {Screen.width}x{Screen.height}, {Screen.fullScreenMode}");
            string feature = progress == null ? null : scenarios[progress.Scenario].Feature;
            for (int i = progress?.Scenario ?? 0; i < scenarios.Count && !restarting; i++)
            {
                Scenario scenario = scenarios[i];
                if (scenario.Feature != feature) Report($"Feature: {feature = scenario.Feature}");
                IEnumerator play = Play(scenario, i, library, progress);
                progress = null;
                while (play.MoveNext()) yield return null;
            }
        }

        private static bool IsRestart(string step) => step.EndsWith(" " + RestartStep);

        /// Waits until the save file on disk has really changed.
        private static IEnumerator Save()
        {
            string file = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Hinterland", "TheLongDark", "Survival", SaveGameSystem.GetCurrentSaveName());
            DateTime before = File.GetLastWriteTimeUtc(file);
            while (!GameManager.AllowedToSave(SaveState.Default)) yield return null;
            GameManager.ForceSaveGame();
            while (File.GetLastWriteTimeUtc(file) == before || SaveGameSystem.IsAsyncSaveRunning()) yield return null;
            for (int i = 0; i < 60; i++) yield return null;
        }

        private static bool IsInGame()
            => !GameManager.IsMainMenuActive() && !GameManager.IsEmptySceneActive()
            && GameManager.GetPlayerTransform() != null && GameManager.AllowedToSave(SaveState.InMemory);

        private IEnumerator Play(Scenario scenario, int number, StepLibrary library, Progress progress)
        {
            if (progress == null) Report($"  Scenario: {scenario.Name}");
            var objects = new Dictionary<Type, object>();
            var context = new TestContext { OutputDirectory = directory, Note = text => Report($"          {text}"), State = progress?.State ?? new() };
            bool ok = progress?.Ok ?? true, canContinue = true;
            for (int index = progress?.Step ?? 0; index < scenario.Steps.Count; index++)
            {
                string step = scenario.Steps[index];
                if (!canContinue)
                {
                    Report($"    skip  {step}");
                    continue;
                }

                string error = null;
                float started = Time.realtimeSinceStartup;
                IEnumerator work = null;
                bool first = true;
                while (true)
                {
                    try
                    {
                        if (first) work = IsRestart(step) ? Save() : library.Bind(step)(objects, context);
                        first = false;
                        if (work == null || !work.MoveNext()) break;
                        if (Time.realtimeSinceStartup - started > StepTimeout) throw new TimeoutException("step took too long");
                    }
                    catch (CheckFailed e)
                    {
                        // A wrong result does not stop the other checks: one run should show every problem.
                        error = e.Message;
                        break;
                    }
                    catch (Exception e)
                    {
                        error = e.ToString();
                        canContinue = false;
                        break;
                    }
                    yield return null;
                }
                ok &= error == null;
                Report(error == null ? $"    ok    {step}" : $"    FAIL  {step}: {error}");
                if (error != null || !IsRestart(step)) continue;

                var next = new Progress { Scenario = number, Step = index + 1, Passed = passed, Failed = failed, Ok = ok, State = context.State };
                File.WriteAllText(progressPath, JsonSerializer.Serialize(next));
                restarting = true;
                yield break;
            }

            foreach (IDisposable disposable in objects.Values.OfType<IDisposable>())
            {
                try
                {
                    disposable.Dispose();
                }
                catch (Exception e)
                {
                    ok = false;
                    Report($"    FAIL  cleanup: {e}");
                }
            }
            if (ok) passed++; else failed++;
        }

        private void Report(string line)
        {
            log.Msg(line);
            File.AppendAllText(reportPath, line + Environment.NewLine);
        }
    }
}
