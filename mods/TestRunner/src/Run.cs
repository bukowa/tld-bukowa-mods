using System.Collections;
using System.Reflection;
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

        private readonly string directory;
        private readonly string reportPath;
        private readonly MelonLogger.Instance log;
        private readonly IEnumerator main;
        private int passed, failed;

        public Run(string directory, MelonLogger.Instance log)
        {
            this.directory = directory;
            this.log = log;
            reportPath = Path.Combine(directory, "report.txt");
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
            foreach (string step in scenarios.SelectMany(s => s.Steps)) library.Bind(step);

            float started = Time.realtimeSinceStartup;
            for (int steady = 0; steady < SteadyFrames; steady = IsInGame() ? steady + 1 : 0)
            {
                if (Time.realtimeSinceStartup - started > StepTimeout) throw new TimeoutException("the save did not load");
                yield return null;
            }

            Report($"Screen: {Screen.width}x{Screen.height}, {Screen.fullScreenMode}");
            string feature = null;
            foreach (Scenario scenario in scenarios)
            {
                if (scenario.Feature != feature) Report($"Feature: {feature = scenario.Feature}");
                IEnumerator play = Play(scenario, library);
                while (play.MoveNext()) yield return null;
            }
        }

        private static bool IsInGame()
            => !GameManager.IsMainMenuActive() && !GameManager.IsEmptySceneActive()
            && GameManager.GetPlayerTransform() != null && GameManager.AllowedToSave(SaveState.InMemory);

        private IEnumerator Play(Scenario scenario, StepLibrary library)
        {
            Report($"  Scenario: {scenario.Name}");
            var objects = new Dictionary<Type, object>();
            var context = new TestContext { OutputDirectory = directory, Note = text => Report($"          {text}") };
            bool ok = true, canContinue = true;
            foreach (string step in scenario.Steps)
            {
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
                        if (first) work = library.Bind(step)(objects, context);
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
