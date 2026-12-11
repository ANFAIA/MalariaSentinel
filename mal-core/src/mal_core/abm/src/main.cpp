// The command line: all the work is in run_cli.cpp, shared with the state API.
#include "mal_abm_fast/run_cli.hpp"

int main(int argc, char** argv) {
    try {
        return mal_abm_fast::run_cli(argc, argv, nullptr);
    } catch (const mal_abm_fast::RunFailed& f) {
        return f.code;
    }
}
