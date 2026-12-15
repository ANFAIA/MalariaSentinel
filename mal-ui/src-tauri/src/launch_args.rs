// SPDX-License-Identifier: MIT
//! The launch options given to the app at start: `mal-ui --options '<json>'`, or the variable `MAL_UI_INITIAL_OPTIONS`
//! when the command line has none. The window fills its launch form with them and launches nothing (contract
//! section 3, `initial_options`). The command line wins over the variable.

use serde_json::Value;

/// The command-line flag that carries the options as one JSON object.
pub const OPTIONS_FLAG: &str = "--options";
/// The environment variable with the same JSON object, read when the command line has no `--options`.
pub const OPTIONS_ENV: &str = "MAL_UI_INITIAL_OPTIONS";

/// The launch options given to the app, or `None`. `args` are the arguments after the program name; `env` is the value
/// of `MAL_UI_INITIAL_OPTIONS`. Errors are domain phrases the window shows as they are.
pub fn initial_options(args: &[String], env: Option<&str>) -> Result<Option<Value>, String> {
    let given = match from_args(args)? {
        Some(text) => Some(text),
        None => env
            .map(str::trim)
            .filter(|t| !t.is_empty())
            .map(str::to_string),
    };
    match given {
        Some(text) => parse(&text).map(Some),
        None => Ok(None),
    }
}

fn from_args(args: &[String]) -> Result<Option<String>, String> {
    for (i, arg) in args.iter().enumerate() {
        if arg == OPTIONS_FLAG {
            return match args.get(i + 1) {
                Some(value) => Ok(Some(value.clone())),
                None => Err("--options needs the launch options as one JSON object".to_string()),
            };
        }
        if let Some(value) = arg.strip_prefix("--options=") {
            return Ok(Some(value.to_string()));
        }
    }
    Ok(None)
}

fn parse(text: &str) -> Result<Value, String> {
    let value: Value = serde_json::from_str(text)
        .map_err(|_| "the launch options are not valid JSON".to_string())?;
    if value.is_object() {
        Ok(value)
    } else {
        Err("the launch options must be a JSON object".to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn nothing_given_means_no_options() {
        assert_eq!(initial_options(&args(&[]), None), Ok(None));
        assert_eq!(initial_options(&args(&["--verbose"]), Some("  ")), Ok(None));
    }

    #[test]
    fn the_command_line_flag_gives_the_object() {
        let got = initial_options(
            &args(&["--options", r#"{"region":"accra-coastal-test","days":12}"#]),
            None,
        );
        assert_eq!(
            got,
            Ok(Some(json!({"region": "accra-coastal-test", "days": 12})))
        );
    }

    #[test]
    fn the_equals_form_and_unrelated_arguments_work_too() {
        let got = initial_options(&args(&["--other", "x", "--options={\"seed\":7}"]), None);
        assert_eq!(got, Ok(Some(json!({"seed": 7}))));
    }

    #[test]
    fn the_environment_variable_is_read_when_there_is_no_flag() {
        assert_eq!(
            initial_options(&args(&[]), Some(r#"{"days":3}"#)),
            Ok(Some(json!({"days": 3})))
        );
    }

    #[test]
    fn the_command_line_wins_over_the_environment() {
        let got = initial_options(
            &args(&["--options", r#"{"days":1}"#]),
            Some(r#"{"days":9}"#),
        );
        assert_eq!(got, Ok(Some(json!({"days": 1}))));
    }

    #[test]
    fn a_flag_without_a_value_is_refused() {
        assert!(initial_options(&args(&["--options"]), None)
            .unwrap_err()
            .contains("--options needs"));
    }

    #[test]
    fn text_that_is_not_json_is_refused_by_name() {
        assert_eq!(
            initial_options(&args(&["--options", "{days:"]), None),
            Err("the launch options are not valid JSON".to_string())
        );
    }

    #[test]
    fn json_that_is_not_an_object_is_refused() {
        assert_eq!(
            initial_options(&args(&[]), Some("[1,2]")),
            Err("the launch options must be a JSON object".to_string())
        );
    }
}
