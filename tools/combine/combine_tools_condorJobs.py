from orchestral.tools import BaseTool
from orchestral.tools.base.field_utils import RuntimeField, StateField
from pathlib import Path
import subprocess
import json
import numpy as np
import math

from .combine_tools import _safe_path, _load_info_json, _write_info_json, _check_primary_keys

def WriteCondorSubFile(output_path, nJobs=1, inputFiles=""):
    submit_path = output_path / "condor.sub"
    text = Path("template_condor_sub.txt").read_text()
    
    if inputFiles != "":
        input_files_line = "transfer_input_files="+inputFiles
    else:
        input_files_line = "# no input files for this job"
        
    submit_path.write_text(text.format(output_path=output_path, nJobs = nJobs, input_files_line=input_files_line))
    return submit_path


class AddRListsToInfoJSONTool(BaseTool):
    """
    Divides a range rMin to rMax into n_points evenly spaced points.
    Then divides those points up among HTCondor jobs with n_points_per_job in each job and saves the job splitting to the info.json file.

    What is added will take the form:

    {<primary_key>:
        {<output_key>:
            {'job_0': <list>, 'job_1': <list>, 'job_2': <list>, ...}
        }
    }

    This will be used e.g. as an input to WriteCondorFiles to run the same combine command for multiple values of r.

    Args:
    primary_keys: a comma-separated list of the primary keys to generate points for
    rMin_key: the key storing the minimum value of r
    rMax_key: the key storing the maximum value of r
    n_points: the total number of points to divide the range rMin - rMax into
    n_points_per_job: the number of points to run in each HTCondor job
    output_key: the key name that will store the grid

    Returns (JSON):
    {"status":"ok"}
    """

    # ========== Runtime Fields ==========
    primary_keys: str = RuntimeField(
        description = 'a comma-separated list of the primary keys to generate grids for'
    )
    rMin_key: str = RuntimeField(
        description = 'the key storing the minimum value of r'
    )
    rMax_key: str = RuntimeField(
        description = 'the key storing the maximum value of r'
    )
    n_points: int = RuntimeField(
        default = 50,
        description = "the total number of points to divide the range rMin - rMax into"
    )
    n_points_per_job: int = RuntimeField(
        default = 10,
        description = "the number of points to run in each HTCondor job"
    )
    output_key: str = RuntimeField(
        description = 'the key name that will store the grid'
    )

    # ========== State Fields ==========
    base_directory: str = StateField(
        description="Working directory"
    )
    #===================================

    def _run(self) -> str:
        #output_path = _safe_path(self.base_directory, f"gridGen/{self.mass}/{self.quantile}".replace(".","p"))
        #if not output_path.exists():
        #    output_path.mkdir(exist_ok=True, parents=True)
        #output_file = output_path / "grid_points.json"
        info_dict = _load_info_json(self.base_directory)
        primary_keys = _check_primary_keys(info_dict,self.primary_keys)

        for pkey in primary_keys:
            info_this_key = info_dict[pkey]
            rMin = info_this_key[self.rMin_key]
            rMax = info_this_key[self.rMax_key]
            r_list = np.linspace(rMin,rMax,self.n_points).tolist()
            n_jobs = math.ceil(self.n_points/self.n_points_per_job)
            rValuesPerJob = {}
            for i in range(n_jobs):
                rValuesPerJob[f"job_{i}"] = r_list[i*self.n_points_per_job:(i+1)*self.n_points_per_job]

            info_dict[pkey][self.output_key] = rValuesPerJob

        file_written = _write_info_json(self.base_directory, info_dict)

        return json.dumps({
            "status": "ok"
        })

class WriteCondorFilesTool(BaseTool):
    """
    Writes the submit and executable files to run Combine commands as HTCondor jobs.
    
    If the argument r_lists_key is used, the command will run for each value of r and the r points will be split over multiple jobs according to what you specified when you ran AddRListsToInfoJSON.

    If the argument r_lists_key is unused (or an empty string), the command will run once.

    With regard to input files, the tool will include the datacard. You must specify any additional input files by adding them to info.json.

    Regarding the output_dir argument, the tool will automatically put results in a sub-directory named for the primary key, so the file path (relative to the current working directory) for the condor .sub/.sh files will look like: <output_dir>/<primary_key>/condor.sh, and when the job runs the output file(s) will be saved to <output_dir>/<primary_key>/<output_root_file>.root

    Args:
    primary_keys: The primary keys for which you want to write condor files
    combine_cmd_key: the key pointing to the combine command you wish to run
    r_lists_key: the key pointing to the output from AddRListsToInfoJSON, if applicable
    input_files_key: the key pointing to the list of input files
    output_dir: the directory in which to save the results of this calculation.

    Returns:
    {'status':'ok'}
    """
    # ========== Runtime Fields ==========
    primary_keys: str=RuntimeField(
        description = 'The primary keys for which you want to write condor files'
    )
    combine_cmd_key: str=RuntimeField(
        description = 'the key pointing to the combine command you wish to run'
    )
    r_lists_key: str=RuntimeField(
        description = 'the key pointing to the output from AddRListsToInfoJSON, if applicable',
        default = ""
    )
    input_files_key: str=RuntimeField(
        description = 'the key pointing to the list of input files',
        default = ""
    )
    output_dir: str=RuntimeField(
        description='the directory in which to save the results of this calculation.'
    )
    # ========== State Fields ==========
    base_directory: str = StateField(description="working directory")

    def _run(self) -> str:
        info_dict = _load_info_json(self.base_directory)
        primary_keys = _check_primary_keys(info_dict, self.primary_keys)
        output_dir = _safe_path(self.base_directory, self.output_dir)
        
        condor_sh_template = "condor_sh_template.txt"
        with open(condor_sh_template,'r') as f:
            condor_file = f.read()
            
        for pkey in primary_keys:
            out_dir_this_job = output_dir / pkey
            out_dir_this_job.mkdir(parents=True, exist_ok=True)
            condor_sh = out_dir_this_job / 'condor.sh'
            info_dict[pkey][self.combine_cmd_key+"_output_dir"] = str(out_dir_this_job)
            combine_cmd = info_dict[pkey][self.combine_cmd_key]
            print(f"pkey={pkey}, combine_cmd={combine_cmd}")
            if self.r_lists_key:
                combine_code = []
                rVals_dict = info_dict[pkey][self.r_lists_key]
                for i,job_id in enumerate(rVals_dict.keys()):
                    rVals_strs = [str(rVal) for rVal in rVals_dict[job_id]]
                    r_list = " ".join(rVals_strs)
                    r_code = [
                        f"if [ $1 -eq {i} ]; then\n",
                        f"rVals=\'{r_list}\'\n",
                        "fi\n\n"
                    ]
                    combine_code += r_code
                combine_cmd += " --singlePoint $rVal -n .POINT.$rVal \n"

                combine_code += [
                    "for rVal in $rVals; do\n",
                    combine_cmd,
                    "done\n\n",
                    "hadd -fk207 higgsCombineTotalOutput_jobId$1.root higgsCombine.*POINT.*.root\n",
                    "rm higgsCombine.*POINT.*root\n" 
                ]
                combine_code_str = " ".join(combine_code)
                nJobs = len(rVals_dict.keys())
            else:
                combine_code_str = combine_cmd
                nJobs = 1
            print(combine_code_str)
            condor_file_this_job = condor_file.format(combine_code=combine_code_str)
            condor_sh.write_text(condor_file_this_job)

            if self.input_files_key:
                input_files = info_dict[pkey][self.input_files_key]
            else:
                input_files = ""
                
            condor_sub = WriteCondorSubFile(out_dir_this_job, nJobs, input_files)

        file_written = _write_info_json(self.base_directory,info_dict)

        return json.dumps({"status": "ok"})
        
class WriteGridGenerationCondorFilesTool(BaseTool):
    """
    Writes the submit and executable files to run grid generation with CMS Combine as HTCondor jobs for a given mass hypothesis and quantile.

    Args:
    mass: The signal mass hypothesis to consider
    quantile: the quantile to consider. One of 0.025, 0.16, 0.5, 0.84, 0.975 or -1, where -1 is the observed limit.
    combine_command: The combine command output by WriteCombineCommand for this mass and quantile
    input_files: The input files to be transferred to the job, as a comma separated list.

    Returns (JSON):
    {"status": "ok", "submit_file": <name>, "executable_file": <name>}
    """

    # ========== Runtime Fields ==========
    mass: int = RuntimeField(
        description = "The signal mass hypothesis to consider"
    )
    quantile: float = RuntimeField(
        default = -1,
        description = "the quantile to consider. One of 0.025, 0.16, 0.5, 0.84, 0.975 or -1, where -1 is the observed limit."
    )
    combine_command: str = RuntimeField(
        description = "The combine command output by WriteCombineCommand for this mass and quantile"
    )
    input_files: str = RuntimeField(
        default = "",
        description = "The input files to be transferred to the job, as a comma separated list."
    )

    # =========== State Fields ===========
    datacards_by_mass: str = StateField(
        description="json file which can be loaded into a python dict with masses as keys and absolute paths to datacards as values"
    )
    base_directory: str = StateField(
        description="Working directory"
    )

    def _run(self) -> str:

        output_path_relative = "gridGen" + f"/{self.mass}/{self.quantile}".replace(".","p")
        output_path_full = _safe_path(self.base_directory, output_path_relative)

        if not output_path_full.exists():
            output_path_full.mkdir(parents=True, exist_ok=True)

        grid_file = _safe_path(output_path_full, "grid_points.json")
        if not grid_file.exists():
            return self.format_error(
                error="File not found",
                reason="The file containing the grid points does not exist",
                context=f"grid_points_file={self.grid_points_file}",
                suggestion="Check that the provided path is correct. Otherwise, run GetGridPoints to generate the file."
            )

        if not "HybridNew" in self.combine_command:
            return self.format_error(
                error="wrong combine method used",
                reason="Grid generation can only be done with the HybridNew method of Combine",
                suggestion="Rerun WriteCombineCommand with combine_method=HybridNew"
            )

        if (self.quantile > 0) and (not "--expectedFromGrid" in self.combine_command):
            return self.format_error(
                error="Did not specify quantile in combine_command",
                reason="If the quantile is NOT -1, the quantile needs to be specified in the method_specific_options string with --expectedFromGrid=[quantile]",
                context=f"combine_command={self.combine_command}",
                suggestion="Rerun WriteCombineCommand and add --expectedFromGrid=[quantile] to the string you input to method_specific_options"
            )

        if not "-T" in self.combine_command:
            return self.format_error(
                error="Did not correctly specify number of toys",
                reason="The number of toys must be specified in the method_specific_options string like -T [number]",
                context=f"combine_command={self.combine_command}",
                suggestion="Rerun WriteCombineCommand and add -T [number of toys] to the string you input to method_specific_options."
            )
            
        if "apptainer exec" in self.combine_command:
            return self.format_error(
                error="wrong run method for condor job",
                reason="combine command starts with 'apptainer exec'",
                suggestion="Rerun WriteCombineCommand with is_condor_job=True"
            )

        # Write condor.sh
        with open(grid_file,'r') as f:
            grid_points_data = json.load(f)

        expected_output_files = []
        executable_path = output_path_full / "condor.sh"
        with executable_path.open('w') as f:
            f.writelines([
                "#!/bin/sh \n",
                "ulimit -s unlimited \n",
                "set -e \n",
                f"if [ -f {str(output_path_full)}/higgsCombineTotalOutput_jobId$1.root ]; then\n",
                f"echo \"the output file {str(output_path_full)}/higgsCombineTotalOutput_jobId$1.root already exists, cancelling job\"\n",
                "exit 0\n",
                "fi\n\n"
            ])
            for job_id in grid_points_data["grid"].keys():
                rVals = grid_points_data["grid"][job_id]
                id_no = str(job_id).split("_")[-1]
                f.write(f"if [[ $1 -eq {id_no} ]]; then \n")
                f.write("rVals='" + " ".join(str(r) for r in rVals)+"' \n")
                f.write("fi \n\n")
                expected_output_files.append(f"higgsCombineTotalOutput_jobId{id_no}.root")

            f.write("for rval in $rVals; do\n")
            cmd = self.combine_command + " --singlePoint $rval -n .POINT.$rval \n"
            f.write(cmd)
            f.write("done\n\n")

            f.writelines([
                "hadd -fk207 higgsCombineTotalOutput_jobId$1.root higgsCombine.*POINT.*.root\n",
                "rm higgsCombine.*POINT.*root"
            ])
        # save the exact command that we wrote
        cmd_file = output_path_full / "combine_command.txt"
        with cmd_file.open("w") as f:
            f.write(cmd)

        # write condor.sub - only thing that changes is output file path and queue number
        nJobs = len(list(grid_points_data["grid"].keys()))
        submit_path = WriteCondorSubFile(output_path_full, nJobs, self.input_files)

        # Write json with expected output
        json_path = output_path_full / "expected_output_files.json"
        with json_path.open("w") as f:
            json.dump({
                "file_list": expected_output_files
            },f)
        
        return json.dumps({
            "status":"ok",
            "submit_file":str(submit_path),
            "executable_file":str(executable_path)
        })

class WriteExtractLimitOutputCondorFilesTool(BaseTool):
    """
    Writes the HTCondor submit and executable files for extacting limits from grid generation, for a given mass and quantile.

    Args:
    mass: the signal mass hypothesis
    quantile: the quantile
    combine_command: The combine command output by WriteCombineCommand for this mass and quantile
    input_files: The input files to be transferred to the job, as a comma separated list.
    make_plot: Will we make a plot of the grid scan range?
    save_test_stats: Will we save the test statistic distributions?

    Returns (JSON):
    {"status": "ok", "submit_file": <name>, "executable_file": <name>}
    """

    # ========== Runtime Fields ==========
    mass: int = RuntimeField(
        description = "the signal mass hypothesis"
    )
    quantile: float = RuntimeField(
        default = -1,
        description = "the quantile"
    )
    combine_command: str = RuntimeField(
        description = "The combine command output by WriteCombineCommand for this mass and quantile"
    )
    input_files: str = RuntimeField(
        default = "",
        description = "The input files to be transferred to the job, as a comma separated list."
    )
    make_plot: bool = RuntimeField(
        default = True,
        description = "Will we make a plot of the grid scan range?"
    )
    save_test_stats: bool = RuntimeField(
        default = False,
        description = "Will we save the test statistic distributions?"
    )
    # ======== State Fields ==========
    base_directory: str = StateField(
        description = "working directory"
    )
    combine_directory: str = StateField(
        description = "/path/to/HiggsAnalysis/CombinedLimit"
    )

    def _run(self)->str:

        limits_dir = _safe_path(self.base_directory, f"limits/{self.mass}/{self.quantile}".replace(".","p"))
        if not limits_dir.exists():
            limits_dir.mkdir(parents=True)

        grid_gen_dir = _safe_path(self.base_directory, f"gridGen/{self.mass}/{self.quantile}".replace(".","p"))
        grid_gen_output = grid_gen_dir / "expected_output_files.json"
        if not grid_gen_output.exists():
            return self.format_error(
                error="File does not exist",
                reason="The file with the location(s) of grid generation results for this mass/quantile does not exist",
                context=f"grid_gen_dir={grid_gen_dir}",
                suggestion="Inform the user that grid generation has not been completed for this combination of mass and quantile."
            )

        if not "HybridNew" in self.combine_command:
            return self.format_error(
                error="wrong combine method used",
                reason="this tool writes HTCondor files for extracting the output of grid generation, which uses the HybridNew method",
                suggestion="rerun WriteCombineCommand with method HybridNew"
            )

        if "-T" in self.combine_command:
            return self.format_error(
                error="wrong method_specific_options in combine command",
                reason="It is not necessary to specify a number of toys in this step",
                suggestion="rerun WriteCombineCommand, removing -T [number] from the method_specific_options string"
            )

        if (self.quantile > 0) and (not "--expectedFromGrid" in self.combine_command):
            return self.format_error(
                error="Did not specify quantile in combine_command",
                reason="If the quantile is NOT -1, the quantile needs to be specified in the method_specific_options string with --expectedFromGrid=[quantile]",
                context=f"combine_command={self.combine_command}",
                suggestion="Rerun WriteCombineCommand and add --expectedFromGrid=[quantile] to the string you input to method_specific_options"
            )
            
        if "apptainer exec" in self.combine_command:
            return self.format_error(
                error="wrong run method for condor job",
                reason="combine command starts with 'apptainer exec'",
                suggestion="Rerun WriteCombineCommand with is_condor_job=True"
            )

        test_stat_script = _safe_path(self.combine_directory, "test/plotTestStatCLs.py")
        if self.make_plot and (not test_stat_script.exists()):
            return self.format_error(
                error="file not found",
                reason="cannot find plotTestStatCLs.py",
                context=f"combine_directory={self.combine_directory}",
                suggestion="inform the user that they have not provided a valid path to HiggsAnalysis/CombinedLimit"
            )

        with grid_gen_output.open('r') as f:
            file_list = json.load(f)["file_list"]

        # make absolute paths for the files
        for i,f in enumerate(file_list):
            file_list[i] = str(grid_gen_dir) + "/" + f

        executable_path = limits_dir / "condor.sh"
        #submit_path = limits_dir / condor.sub
        merged_grid_file = "higgsCombineGridOutput.root"
        
        with executable_path.open('w') as f:
            f.writelines([
                "#!/bin/sh \n",
                "ulimit -s unlimited \n",
                "set -e \n\n",
                f"hadd {merged_grid_file} {" ".join(file_list)} \n\n"
            ])
            cmd = self.combine_command
            plot_file = f"limit_scan_m{self.mass}_q{self.quantile}.pdf"
            if self.make_plot:
                cmd += f" --plot={plot_file} "
                
            cmd += f" --grid={merged_grid_file} --readHybridResults -n .LimitOutput "
            
            f.write(cmd + "\n")

            if self.save_test_stats:
                f.write(f"\npython3 plotTestStatCLs.py --input {merged_grid_file} --poi r --val all --mass {self.mass}\n")

        cmd_file = limits_dir / "combine_command.txt"
        with cmd_file.open("w") as f:
            f.write(cmd)
            
        if self.save_test_stats:
            # Depending on how you have combine setup and how you run jobs,
            # this script may not be available in your job without transferring it as an input file.
            if not self.input_files=="":
                input_files = self.input_files + "," +str(test_stat_script)
            else:
                input_files = str(test_stat_script)
            
        submit_path = WriteCondorSubFile(limits_dir, 1, input_files)

        expected_output = [merged_grid_file, "higgsCombine*LimitOutput*.root"]
        if self.make_plot:
            expected_output.append(plot_file)
        if self.save_test_stats:
            expected_output.append("test_stat_distributions.root")

        expected_outputs_file = limits_dir / "expected_output_files.json"
        with expected_outputs_file.open('w') as f:
            json.dump({"file_list": expected_output},f)
        
        return json.dumps({
            "status":"ok",
            "executable_file": str(executable_path),
            "submit_file": str(submit_path)
        })

class CheckJobOutputTool(BaseTool):
    """
    Checks that the actual output of an HTCondor job submission matches the expected output.

    Args:
    mass: The signal mass hypothesis being considered
    quantile: the quantile to consider. One of 0.025, 0.16, 0.5, 0.84, 0.975 or -1, where -1 is the observed limit.
    output_directory: the name of the directory in which output you are checking is stored. One of gridGen or limits

    Returns (JSON):
    {"status": "ok", "all_files_exist": True}
    """

    # ========== Runtime Fields ==========
    mass: int = RuntimeField(
        description = "The signal mass hypothesis being considered"
    )
    quantile: float = RuntimeField(
        description = "the quantile to consider. One of 0.025, 0.16, 0.5, 0.84, 0.975 or -1, where -1 is the observed limit."
    )
    output_directory: str = RuntimeField(
        description = "the name of the directory in which output is stored, One of gridGen or limits"
    )

    # ========== State Fields ==========
    base_directory: str = StateField(
        description = "working directory"
    )

    def _run(self) -> str:
        base_path = Path(self.base_directory + f"/{self.output_directory}/{self.mass}/{self.quantile}".replace(".","p"))
        file_to_read = base_path / "expected_output_files.json"
        if not file_to_read.exists():
            return self.format_error(
                error = "file not found",
                reason = "the file containing the list of expected output filenames does not exist",
                context=f"file path={file_to_read}",
                suggestion="check that the provided output directory is correct"
            )

        with file_to_read.open("r") as f:
            file_contents = json.load(f)

        file_list = file_contents["file_list"]

        missing_files = []
        for filename in file_list:
            #path_to_check = base_path / filename
            #if not path_to_check.exists():
                #missing_files.append(str(path_to_check))
            found_files = list(base_path.glob(filename))
            if len(found_files)==0:
                missing_files.append(str(base_path / filename))

        if len(missing_files)>0:
            return self.format_error(
                error = "missing output files",
                reason = f"{len(missing_files)} files are missing from the output of the condor submission for mass {self.mass} GeV, quantile {self.quantile}",
                context = f"missing files={", ".join(missing_files)}",
                suggestion = f"Check that the provided output directory is correct. If the output directory is correct, the job most likely had a problem. Check the contents of the condor*.out and condor*.err files in the directory {base_path}."
            )

        return json.dumps(
            {"status": "ok",
             "all_files_exist": True}
        )

class LookupRRangeTool(BaseTool):
    """
    Looks up the range of signal strength r to be considered in a grid generation calculation for a given mass and quantile.

    Args:
    mass: The signal mass hypothesis to use
    quantile: the quantile to consider. One of 0.025, 0.16, 0.5, 0.84, 0.975 or -1, where -1 is the observed limit.

    Returns (JSON):
    {"status": "ok", "rMin": <float>, "rMax", <float>}
    """

    # ========== Runtime Fields ==========
    mass: int = RuntimeField(
        description = "The signal mass hypothesis to use"
    )
    quantile: float = RuntimeField(
        description = "the quantile to consider. One of 0.025, 0.16, 0.5, 0.84, 0.975 or -1, where -1 is the observed limit."
    )

    # ========== State Fields ==========
    base_directory: str = StateField(
        description = "working directory"
    )

    def _run(self) -> str:
        filepath = _safe_path(self.base_directory, "gridGen")
        rRangesFile = filepath / "rRangesByMassAndQuant.json"

        if not rRangesFile.exists():
            return self.format_error(
                error = "file does not exist",
                reason = f"no rRangesByMassAndQuant.json file found in {base_directory}/gridGen",
                suggestion = "Run InitializeRRagnes to create it"
            )
            
        with rRangesFile.open('r') as f:
            rRanges = json.load(f)

        mass = str(self.mass)
        quant = str(self.quantile)
        rMin = rRanges[mass][quant]["rMin"]
        rMax = rRanges[mass][quant]["rMax"]
        return json.dumps({
            "status": "ok",
            "rMin": rMin,
            "rMax": rMax,
            "mass": self.mass,
            "quantile":self.quantile
        })

class InitializeRRangesTool(BaseTool):
    """
    Uses the result of an asymptotic limit calculation to guess the r ranges for a grid generation calculation. Gets r ranges for all masses and quantiles at the same time, so you only need to run this once.
    Results are saved to gridGen/rRangesByMassAndQuant.json

    Args:
    asymptotic_limits_file: the json file containing asymptotic limits on r, relative to the working directory.

    Returns (JSON):
    {"status": "ok", "output_file": <name>}
    """

    # ========== Runtime Fields ===========
    asymptotic_limits_file: str = RuntimeField(
        default = "AsymptoticLimits/limits_all.json",
        description = "the json file containing asymptotic limits on r, relative to the working directory."
    )

    # ========== State Fields ==========
    base_directory: str = StateField(
        description = "working directory"
    )

    def _run(self) -> str:
        gridGenPath = _safe_path(self.base_directory, "gridGen")
        if not gridGenPath.exists():
            gridGenPath.mkdir(parents=True)
        
        output_path = gridGenPath / "rRangesByMassAndQuant.json"

        limits_file_full = _safe_path(self.base_directory, self.asymptotic_limits_file)
        with limits_file_full.open('r') as f:
            asymptotic_limits = json.load(f)

        #print(asymptotic_limits)
        rRanges = {}
        # Default is 0.5 to 2*[asymptotic_limit] for observed and high quantiles, 3*limit for low quantiles.
        for mass in asymptotic_limits.keys():
            rRanges[mass] = {}
            for quant in asymptotic_limits[mass].keys():
                limit = asymptotic_limits[mass][quant]
                rMin = 0.5*limit
                if float(quant) > 0 and float(quant) < 0.5:
                    rMax = 3*limit
                else:
                    rMax = 2*limit
                rRanges[mass][quant] = {}
                rRanges[mass][quant]["rMin"] = rMin
                rRanges[mass][quant]["rMax"] = rMax

        with output_path.open('w') as f:
            json.dump(rRanges, f)

        return json.dumps({
            "status":"ok","output_file":str(output_path)
        })