---
name: combine
bundle: combine
description: Run CMS Combine to perform statistical analysis tasks and plot results.
---

# Common terminology

- Limits: Boundaries on some parameter of interest. See below section "Limits".
  
- Mass hypothesis: the mass of a particle which has not been observed experimentally. We often set limits as a function of mass hypothesis.

- Signal strength: A fraction of the event yield for the signal process. For example, if the signal prediction is 10 events, a signal strength of 0.5 would correspond to 5 events and a signal strength of 1.5 would correspond to 15 events.

# Limits

One of the most common tasks in CMS Combine is setting limits on possible values for a parameter of interest.
Usually, this parameter is the signal strength, called `r`.
In some sources that explain the underlying statistics, the greek letter mu may be used instead of `r`.

When we search for a new particle, we set an upper limit on `r`.
That is, our calculation returns that `r` must be less than some value.

There are two varieties of limits: expected and observed.

- The observed limit is one number, obtained based on the observed data yield.
  
- The expected limits are one number for each quantile and the median: 0.025, 0.016, 0.5, 0.84, and 0.975. 0.5 is usually called the median expected limit. These may be expressed as percentages, e.g. 50% instead of 0.5. The median expected limit is the value we expect if the hypothesized process does not exist, and the quantiles are the uncertainties on the median expected value.

- In Combine, sometimes the observed limit is coded internally as the quantile -1. 

Typically, we calculate limits for several different values of some physical quantity, such as signal mass hypothesis. 

Combine has two methods for setting limits:

- `AsymptoticLimits`: Simple, fast calculation which relies on an approximation that is valid for large event yields. Uses the LHC-style test statistic. This method prdouces limits for all quantiles and the observed limit in a single command, unless it is blinded, in which case it omits the observed limit.

- `HybridNew`: Calculates limits by throwing toys in the signal+background and background-only hypotheses, then comparing the resulting distributions. Accurate for any magnitude of event yields as long as a large number of toys are used, but can become computationally intensive. Note that `HybridNew` uses `-T` to specify number of toys, in contrast to other Combine methods that use `-t`.

    - `HybridNew` can be used with a few different combinations of test statistic and nuisance parameter treatment. The options for these are given below:
      
        - Most often used is LHC-style, which is so common it has a shortcut option: `--LHCmode LHC-limits`
 
        - LEP-style: `--testStat LEP --generateNuisances=1 --fitNuisances=0`
 
        - TEV-style: `--testStat TEV --generateNuisances=0 --generateExternalMeasurements=1 --fitNuisances=1`
 
    - `HybridNew` runs one quantile of expected limit or the observed limit per command. For expected limits, use the `--expectedFromGrid=[quantile]` option. For observed limits, omit the `--expectedFromGrid` option. Note that the use of this option does NOT automatically imply a grid generation calculation. `HybridNew` can be run as a single Combine command in the same way as `AsymptoticLimits`, it just takes longer.
 
    - Example `HybridNew` command to run interactivley: `combine -M HybridNew [datacard] --LHCmode LHC-limits --expectedFromGrid=0.5 --rMin 0.5 --rMax 1.5 -s -1 -T 100` -> This would run a limits with toys calculation using 100 toys, setting the minimum r to 0.5 and maximum r to 1.5, for the median expected limit.

## Special Case

Both methods (`AsymptoticLimits` and `HybridNew`) can be made more accurate by scanning over many values of `r`, see below section on [grid generation](#Special-case:-grid-generation). 

# The info.json file

All tools in this bundle read from and/or write to a file called `info.json`, which lives in the current working directory. 
You create this file by running `InitializeInfoJSON`, which creates the file based on an input `.yaml` file provided by the user.
The file output by this tool is structured like:

```json
{
    'primary_key_1': {
        'mass': <number>,
        'datacard': <path/to/datacard_file_1.txt>
    },
    'primary_key_2': {
        'mass': <number>,
        'datacard': <path/to/datacard_file_2.txt>
    }
}
```

It may contain additional information configured by the user.

## Primary keys

The primary keys are the labels provided by the user describing parameters of the signal hypothesis in the given datacard, such as mass, Yukawa coupling (usually lambda), and/or branching fraction (usually beta).
Often, we wish to run the same calculation for many different combinations of parameters of the signal hypotheses, so the tools support performing the same operation for many primary keys by giving them as a comma-separated list.

## Adding information

Example call of `AddToInfoJSON`:

Assuming info.json looks like the above example, calling `AddToInfoJSON` as follows

`primary_keys='primary_key_1,primary_key_2', new_key='rMin', values='0.1,0.2', data_type='float'`

will add the new key `rMin` under each primary key and the info.json file now looks like:

```json
{
    'primary_key_1': {
        'mass': <number>,
        'datacard': <path/to/datacard_file_1.txt>,
        'rMin': 0.1
    },
    'primary_key_2': {
        'mass': <number>,
        'datacard': <path/to/datacard_file_2.txt>,
        'rMin': 0.2
    }
}
```

Then the new key can be used by later tools. 
E.g. `WriteCombineCommand` (see next section) could be called with `primary_keys='primary_key_1,primary_key_2'` and `rMin_key='rMin'` to write Combine commands for both keys in a single tool call with the minimum `r` for `primary_key_1` set to 0.1 and the minimum `r` for `primary_key_2` set to 0.2.

## Logging

Tools which produce an output file, such as `RunCombineCommand` and `WriteCondorFiles`, will add the location of the output to the info.json file, so it also serves as a log of what has been done and where the outputs are stored.

# Building a command in CMS Combine

Details about the inputs to `WriteCombineCommand` are provided below:

Important: The `info.json` file MUST contain the keys 'mass' and 'datacard' for each primary key you wish to run over

Arguments:

The arguments `primary_keys`, `rMin_key` and `rMax_key` are keys in the info.json file. `rMin_key` and `rMax_key` are optional. If not specified, commands will use Combines's default of `rMin=0` and `rMax=20`.

`output_key` is the new key which will be added to info.json to store the command. Over the course of a long calculation, you may run multiple commands to accomplish different tasks, so give this key a meaningful name based on what the command does, e.g. `cmd_asymptoticLimits`.

The remaining arguments are details about the command we would like to write.

 - Method: dictates which task Combine will run. For example, will it produce limits, or run a significance calculation, or do a likelihood scan? A list of available methods is given in **`references/combine_help.txt`**.

 - Method specific options: An option or combination of options specific to a given Combine method. Put these options into a single string.

 - User options: In some cases, the user may specify additional options they want you to use. Put these options into a single string. These are IN ADDITION TO the method specific options and DO NOT replace them.

 - container: True/False, will we run the command in a container? If you are not sure, ask the user.

`method_specific_options` and `user_options` can take placeholders enclosed in {} IF AND ONLY IF the placeholder exists as a key in info.json. For example:

If the contents of info.json look like:

```json
{
    'MLQ300': {
        'mass': 300,
        'datacard': 'datacard_300.txt',
        'my_custom_value': 0.1
    }
}
```

Then `user_options` could take an input like:

`--setParameters param_x={my_custom_value} --freezeParameters param_x`

This would add the options `--setParameters param_x=0.1 --freezeParameters param_x` to the combine command for primary key `MLQ300`.

# Running

## Interactively

For tasks you run interactively (i.e. NOT as HTCondor jobs) a `RunCombineCommand` tool is provided.
It reads a command from info.json and runs it. 
This tool DOES NOT support running over multiple primary keys at once.

`RunCombineCommand` will add the location of the output file to info.json.
The tool will automatically create sub-directories for each primary key within the directory specified as `output_directory`.

## Long-running jobs

For long running calculations, or to run the same command for many primary keys, a `WriteCondorFiles` tool is provided to write the executable and sumbit files to run jobs on HTCondor.
This tool relies on fill-in-the-blank style templates for the condor.sub and condor.sh files, which are filled in based on the tool inputs and info.json contents.

You specify: the primary keys as a comma-separated list, the key containing the combine command (which must exist for each primary key), the output directory (which will be created by the tool), the key pointing to the list of input files, and (if applicable) a list of `r` values to run over.

The tool will automatically create sub-directories for each primary key within `output_dir`.

If the argument `r_lists_key` is empty, the tool will generate files where each job runs one combine command.

`WriteCondorFiles` will add the output directory for each job (or set of jobs if multiple jobs run from one condor.sub file) to the info.json file. 
It can't add the output filenames because Combine puts the random seed in the filename, so the exact name is not known ahead of time.
Instead, a `FindCombineOutputFiles` tool is provided to search for the output files and add their names to info.json.

### Special case: grid generation

Sometimes we wish to run the same command with `r` fixed at different values.
This is called "grid generation", and you can read more about it in **`references/gridGeneration.md`**. 
The lists of r values, split up among several condor jobs, can be added to info.json by calling `AddRListsToInfoJSON`.
If the key added by `AddRListsToInfoJSON` is provided to `WriteCondorFiles` in the `r_lists_key` argument, then the resulting condor files will run grid generation with multiple jobs submitted by each `condor.sub` file.

It is NOT recommended to run grid generation interactively.

# More Information

For more information about options that can be passed to Combine, see the Combine help menu in **`references/combine_help.txt`**.
This file is broken up into sections depending on the Combine method (`-M` argument), so that you know which options are relevant for the chosen method.