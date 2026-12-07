In some cases, a limit calculation will require greater accuracy than what we get in the output of a single Combine command.
In this case, we generate a "grid" (a list of values) for the signal strength `r` and run Combine for each point on the grid.
This is done with method `AsymptoticLimits` or `HybridNew`.

# Generating the grid

This is computationally intensive and should be run as HTCondor computing jobs.
A typical workflow to produce the condor submit and executable files is detailed below:

1. Use `AddToInfoJSON` to add the minimum and maximum `r` values for each primary key, if you have not already done this.

2. Call `WriteCombineCommand` to write the command for each primary key. If the method is `HybridNew`, you will need to add the options `--saveHybridResult --saveToys --clsAcc=0`. 

3. Call `AddRListsToInfoJSON` to split the `r` range into points, divide the points into separate lists for each condor job, and save the results to info.json for each primary key

4. Call `WriteCondorFiles` to write the condor.sh and condor.sub files for each primary key. Set the `r_lists_key` argument to the key you added in step (3). The tool will add the option `--signlePoint [rVal]` to the Combine command, then wrap it in a for loop over all values of `r` in the list for this job.

All of the tools in the above list can take a comma-separated list in the `primary_keys` argument to run over multiple primary keys in one tool call.

# Reading the limit from the grid

AsymptoticLimits: add the option `--getLimitsFromGrid [root file]`

HybridNew: add the options `--readHybridResults --grid=[root file]`. Additionally, add `--plot=limit_scan.png` to make a plot of the CLs vs `r` scan, which is useful for validating the calculation. For instructions on how to read the limit scan plot, see **`references/evaluatingLimitScan.md`**.

In both cases, `[root file]` is the file containing the results of the grid generation calculation for this primary key (or primary key and quantile in the `HybridNew` method, see note below).
You may have to write a simple script to merge output of multiple jobs with `hadd` so that you have a single grid file to read from.

This step is fast, so if you have only a few primary keys you can run it interactively. 
If you have many, it is easier to run them as condor jobs (note that you will not need the `r_lists_key` argument)

# A note about the `HybridNew` method: 

The `HybridNew` method requires each quantile and the observed limit to be run separately. 
So, for each primary key, you will have up to 6 versions of this calculation (2.5%, 16%, 50%, 84%, 97.5%, observed).
It is recommended to keep track of this in how you name the keys and output directories. 
For example, for the median expected (50%) quantile, you might name the keys:
`rMin_50`, `rMax_50`, `cmd_HybridNew_50`, `r_lists_50`
and the `output_dir` argument in `WriteCondorFiles` might be `HybridNewGrid_50`