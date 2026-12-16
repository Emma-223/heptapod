from orchestral.tools import BaseTool
from orchestral.tools.base.field_utils import RuntimeField, StateField
from pathlib import Path
import subprocess
import json
import yaml
from ROOT import TFile, TTree

def _safe_path(base_directory: str, filename: str) -> Path:
    """Resolve a file name inside base_directory, and refuse to escape it."""
    root = Path(base_directory).resolve()
    full = (root / filename).resolve()
    if root not in full.parents and full != root:
        raise ValueError(f"path escapes the working directory: {filename}")
    return full

def _load_info_json(base_directory):
    """Load the info.json file"""
    file_path = _safe_path(base_directory, "info.json")
    if not file_path.exists():
        raise FileNotFoundError("Could not find info.json file")
    with file_path.open('r') as f:
        info_dict = json.load(f)
    return info_dict

def _write_info_json(base_directory, info_dict):
    """write (or re-write) the info.json file"""
    file_path = _safe_path(base_directory, "info.json")
    with file_path.open('w') as f:
        json.dump(info_dict,f,indent=2)
    return str(file_path)

def _check_primary_keys(info_dict, key_list):
    """Check the given list of primary keys against what is actually in info_dict. If all exist, return them as a list"""
    keys = key_list.split(",")
    missing_keys = []
    for key in keys:
        if not key in info_dict:
            missing_keys.append(key)
    if missing_keys:
        raise KeyError(f"keys {missing_keys} are not present in info.json")
    return keys
    

class InitializeInfoJSONTool(BaseTool):
    """
    Initializes the info.json file that most other tools depend on. The output of this tool contains the primary keys and datacard paths, as well as any additional information specified by the user in the initial_inputs.yaml file.
    Returns a list of the primary keys.

    Returns:
    {"status": "ok", "info_json_file": <name>, "primary_keys": <string>}

    Errors:
    Returns a formatted error if the info.json file already exists, or if no datacard exists for a given key.
    """
    # ========== State Field =========
    base_directory: str = StateField(
        description="Working directory"
    )

    def _run(self)->str:
        yaml_file_path = _safe_path(self.base_directory,"initial_inputs.yaml")
        if not yaml_file_path.exists():
            return self.format_error(
                error="file not found",
                reason="no initial_inputs.yaml file in the current working directory",
                suggestion="inform the user that they have not provided the inital_inputs.yaml file"
            )
            
        json_file_path = _safe_path(self.base_directory,"info.json")
        if json_file_path.exists():
            return self.format_error(
                error="file already exists",
                reason="an info.json file already exists in the current working directory"
            )

        with yaml_file_path.open('r') as f:
            try:
                info_dict = yaml.safe_load(f)
            except Exception as e:
                return self.format_error(
                    error="could not load initial_inputs.yaml",
                    reason="something went wrong when loading initial_inputs.yaml",
                    context=f"the following error message occurred: {e}",
                    suggestion="if the error appears to be a formatting issue, try to edit initial_inputs.yaml to correct it. Otherwise, stop and notify the user"
                )
            
        #check for existence of datacards
        missing_cards = []
        for key in info_dict.keys():
            try:
                datacard = info_dict[key]['datacard']
            except KeyError as e:
                return self.format_error(
                    error="no datacard found",
                    reason=f"the info loaded from initial_inputs.yaml did not contain an entry info_dict[{key}]['datacard']",
                    context=f"keys present for entry {key} = {info_dict[key].keys()}",
                    suggestion="if the error seems simple, like a typo in initial_inputs.yaml, try to fix it. Otherwise, stop and inform the user"
                )
            #We found the datacard path, now check that it exsits
            if not Path(datacard).exists():
                missing_cards.append(datacard)
                
        if len(missing_cards):
            return self.format_error(
                error="missing files",
                reason=f"the following datacard paths do not exist:{missing_cards}",
                suggestion=f"stop and inform the user that they have provided invalid datacard paths in initial_inputs.yaml"
            )
            
        file_written = _write_info_json(self.base_directory, info_dict)
        key_list = list(info_dict.keys())
        key_str = ",".join(key_list)
        return json.dumps({
            "status":"ok", "info_json_file":file_written, "primary_keys": key_str
        })

class AddToInfoJSONFileTool(BaseTool):
    """
    Adds information to the info.json file. 

    Args:
    primary_keys: The primary keys for which the info will be added. Use a comma-separated list to add the same info for multiple keys.
    new_key: the name of the new key
    values: the value(s) associated with the new key. Can take a comma-separated list in the same order as the list of primary keys
    data_type: the data type of the values, e.g. 'int', 'str', 'bool', 'float'.

    Example:
    { '300': {'datacard': <path>}, '400': {'datacard': <path>} }
    -> primary_keys='300', new_key='scale_factor', values='0.001316' ->
    { '300': {'datacard': <path>, 'scale_factor': 0.001316}, '400': {'datacard': <path>} }
    -> primary_keys='300,400', new_key='rMax', values='10,15' ->
    { '300': {'datacard': <path>, 'scale_factor': 0.001316, 'rMax': 10}, '400': {'datacard': <path>, 'rMax': 15} }
    """

    # ========== Runtime Fields ==========
    primary_keys: str = RuntimeField(
        description = 'The primary keys for which the info will be added. Use a comma-separated list to add the same info for multiple keys.'
    )
    new_key: str = RuntimeField(
        description = 'the name of the new key'
    )
    values: str = RuntimeField(
        description = 'the value(s) associated with the new key. Can take a comma-separated list in the same order as the list of primary keys'
    )
    data_type: str = RuntimeField(
        description = 'the data type of the values, one of \'int\', \'str\', \'bool\', \'float\''
    )
    # ========== State Fields ==========
    base_directory: str = StateField(
        description = 'working directory'
    )

    def _run(self) -> str:
        
        info_dict = _load_info_json(self.base_directory)
            
        value_list = self.values.split(",")
        primary_key_list = _check_primary_keys(info_dict, self.primary_keys) #self.primary_keys.split(",")

        for i,val in enumerate(value_list):
            primary_key = primary_key_list[i]
                
            if 'str' in self.data_type.lower():
                val_to_use = val
            elif 'int' in self.data_type.lower():
                val_to_use = int(val)
            elif 'float' in self.data_type.lower():
                val_to_use = float(val)
            elif 'bool' in self.data_type.lower():
                if 'false' in val.lower():
                    val_to_use=False
                else:
                    val_to_use=True
            else:
                return self.format_error(
                    error="unkown data type",
                    reason="the provided data type is not one of str, int, float or bool",
                    context=f"data_type={self.data_type}"
                )
            info_dict[primary_key][self.new_key] = val_to_use

        file_written = _write_info_json(self.base_directory, info_dict)

        return json.dumps({"status": "ok"})

class WriteCombineCommandTool(BaseTool):
    """
    Writes a command for CMS Combine based on the contents of the info.json file.
    The info.json file MUST contain the keys 'mass' and 'datacard' for each primary key you wish to run over.
    
    The key 'seed' is optional. It is used to set the seed combine uses for randomization. If this key is not in info.json, then combine will choose a randomly-generated seed.

    If the inputs 'rMin_key' and 'rMax_key' are left as empty strings, the minimum and maximum allowed values of r will default to 0 and 20, respectively.

    Args:
        combine_method: The method of Combine to run. See references/combine_help.txt for available methods.
        primary_keys: a comma-separated list of the primary keys in info.json to write commands for. Use 'all' to loop over all keys.
        output_key: the key that will be used to store the command in info.json. Choose a short but descriptive name such as 'cmd_asymptotic' or 'cmd_toys_grid_0p5'.
        rMin_key: the key storing the minimum value of r
        rMax_key: the key storing the maximum value of r
        method_specific_options: specific options for the chosen method.
        user_options: extra options provided by the user. Do not put anything in this argument unless the user gives you the specific option(s) to add. This can contain placeholders inside {} IF AND ONLY IF the placeholder name is present as a key in info.json.
        container: True/False, will the command be run in a container?

    Returns (JSON):
        {status: "ok"}
    """
    
    # =========== Runtime fields ==========
    combine_method: str = RuntimeField(
        description="The method of Combine to run. One of AsymptoticLimits, HybridNew, or MultiDimFit."
    )
    primary_keys: str = RuntimeField(
        description="a comma-separated list of the primary keys in info.json to write commands for. Use 'all' to loop over all keys"
    )
    output_key: str = RuntimeField(
        description="the key that will be used to store the output command in info.json"
    )
    rMin_key: str = RuntimeField(
        description = 'the key storing the minimum value of r'
    )
    rMax_key: str = RuntimeField(
        description = 'the key storing the maximum value of r'
    )
    method_specific_options: str = RuntimeField(
        default="",
        description="specific options for the chosen method."
    )
    user_options: str = RuntimeField(
        default="",
        description="extra options provided by the user. Do not put anything in this argument unless the user gives you the specific option(s) to add."
    )
    container: bool = RuntimeField(
        default = False,
        description = "True/False, will the command be run in a container?"
    )

    # ========== State fields ==========
    base_directory: str = StateField(
        description="Working directory"
    )
    combine_container: str = StateField(
        default = "",
        description = "The singularity container to run in, if using"
    )
    #===================================

    def _run(self) -> str:

        info_dict = _load_info_json(self.base_directory)
        if self.combine_container != "":
            if not Path(self.combine_container).exists():
                return self.format_error(
                    error="Container does not exist",
                    reason="A path to a container was provided, but the file does not exist",
                    context=f"combine_container={self.combine_container}",
                    suggestion="Check combine_container when constructing the tool"
                )

        # combine -M [method] [datacard] [options]
        #combine_command = f"combine -M {self.combine_method} {datacard_file} -m {self.mass} --seed {self.seed} --rMin {self.rMin} --rMax {self.rMax} "
        if self.primary_keys.lower()=='all':
            key_list = info_dict.keys()
        else:
            key_list = _check_primary_keys(info_dict, self.primary_keys)#self.primary_keys.split(",")
            
        for primary_key in key_list:
            info_this_key = info_dict[primary_key]
            combine_command = f"combine -M {self.combine_method} "
            combine_command += r"{datacard} -m {mass} "
            if 'seed' in info_this_key:
                combine_command += r" -s {seed} "
            else:
                combine_command += " -s -1 "
            if self.rMin_key:
                combine_command += r" --rMin {" + f"{self.rMin_key}" + r"} "
            if self.rMax_key:
                combine_command += r" --rMax {" + f"{self.rMax_key}" + r"} "
                
            combine_command += " " + self.method_specific_options
            combine_command += " " + self.user_options
            try:
                combine_command = combine_command.format(**info_this_key)
            except KeyError as e:
                return self.format_error(
                    error=e,
                    reason=f"one or more of the requested keys are not in info.json for primary key {primary_key}",
                    context=f"available keys={info_this_key.keys()}"
                )

        # run in a container if one was provided, otherwise don't
            datacard_directory = Path(info_this_key['datacard']).parent
            if self.container:
                cmd_to_run = "apptainer exec --no-home -B " + self.base_directory + " -B " + str(datacard_directory) + " " + self.combine_container + " " + combine_command
            else:
                cmd_to_run = combine_command

            info_dict[primary_key][self.output_key] = cmd_to_run
            
        file_written = _write_info_json(self.base_directory, info_dict)    
        return json.dumps(
            {"status": "ok"}
        )
        

class RunCombineCommandTool(BaseTool):
    """
    Gets a combine command from info.json and runs it in a terminal, then records the name of the output file to info.json. 
    You create the command by calling WriteCombineCommand. 
    Returns the name of the output root file and the key name used to store the file path in info.json

    Args:
        primary_key: The primary key for which you want to run the command
        command_key: The name of the key holding the combine command for this primary key, e.g. 'cmd_asymptotic'
        output_directory: The name of the output directory to store the results. The output file will go in a sub-folder named after the primary key like [output_directory]/[primary_key]

    Returns (JSON):
        {"status": "ok", "output_root_file": "<name>", "output_key": "<name>"}
    """

    #========== Runtime Fields ==========
    primary_key: str = RuntimeField(
        description = 'The primary key for which you want to run the command'
    )
    command_key: str = RuntimeField(
        description = 'The name of the key holding the combine command for this primary key'
    )
    output_directory: str = RuntimeField(
        description = 'The name of the output directory to store the results'   
    )

    #========== State Fields ==========
    base_directory: str = StateField(
        description="Working directory"
    )
    
    def _run(self) -> str:
        info_dict = _load_info_json(self.base_directory)
        
        output_dir = _safe_path(self.base_directory, f"{self.output_directory}/{self.primary_key}")
        if not Path(output_dir).is_dir():
            Path(output_dir).mkdir(parents=True)

        # save exact command that was run for later reference
        #cmd_file = output_dir / "command_{}_{}.txt".format(self.combine_method,self.mass)
        #cmd_file.write_text(self.combine_command)
        #Above not necessary if we store the command in the info.json file
        combine_command = info_dict[self.primary_key][self.command_key]
        # run command in output_dir so the root file ends up there
        process = subprocess.run(combine_command.split(),capture_output=True,text=True,cwd=output_dir)

        # save stderr and stdout for later reference
        output_lines = process.stdout.split("\n")
        std_out_file = output_dir / "std_out_{}.txt".format(self.command_key)
        std_err_file = output_dir / "std_err_{}.txt".format(self.command_key)
        std_out_file.write_text(process.stdout)
        std_err_file.write_text(process.stderr)
        
        # the random seed is useful in making sure we get the right file
        seed = ""
        for line in output_lines:
            if "seed" in line:
                seed = line.split()[-1]

        # How the output file should look. We should find exactly one file that matches this pattern.
        output_pattern = "higgsCombine*"+str(info_dict[self.primary_key]['mass'])+"*"+seed+"*"+".root"

        output_file = list(Path(output_dir).glob(output_pattern))
        if len(output_file) == 0:
            return self.format_error(
                error="No output file produced",
                reason="The command did not produce a root file following the expected pattern: "+output_pattern,
                suggestion="Check the contents of: "+str(std_err_file)
            )
        if len(output_file) > 1:
            return self.format_error(
                error="Found too many files",
                reason="Found more than one root file matching the expected pattern: "+output_pattern,
                suggestion="Check that the output of each command is being saved to a separate directory"
            )
            
        output_name = str(output_file[0])

        info_dict[self.primary_key][self.command_key+"_output_file"] = output_name
        file_written = _write_info_json(self.base_directory, info_dict)

        return json.dumps(
            {
                "status": "ok",
                "output_root_file": output_name,
                "output_key": self.command_key+"_output_file"
            }
        )


class FindCombineOutputFilesTool(BaseTool):
    """
    Finds output files of the form 'higgsCombine*.root' and adds their paths to the info.json file.

    Args:
        primary_keys: a comma-separated list of the primary keys you wish to run over
        output_dir_key: the key in info.json pointing to the output directories you wish to search
        required_text: if specified, the filename must contain this text. Can take a comma-separated list of mutliple strings. Note that the tool requires the text 'higgsCombine' by default.
        expected_n_files: the number of files you expect to find. Defaults to 1. Use -1 if you do not know how many files.

    Returns:
        {'status':'ok'}
    """

    # ========== Runtime Fields ==========
    primary_keys: str=RuntimeField(
        description='a comma-separated list of the primary keys you wish to run over'
    )
    output_dir_key: str=RuntimeField(
        description='the key in info.json pointing to the output directories you wish to search'
    )
    required_text: str=RuntimeField(
        description='if specified, the filename must contain this text. Can take a comma-separated list of mutliple strings.',
        default = ""
    )
    expected_n_files: int=RuntimeField(
        description='the number of files you expect to find. Defaults to 1. Use -1 if you do not know how many files.',
        default=1
    )

    # ========== State Field ==========
    base_directory: str=StateField(
        description='working directory'
    )

    def _run(self) -> str:
        info_dict = _load_info_json(self.base_directory)

        if self.primary_keys =='all':
            primary_keys = info_dict.keys()
        else:
            primary_keys = _check_primary_keys(info_dict, self.primary_keys)

        if self.required_text:
            required_list = self.required_text.split(",")

        for pkey in primary_keys:
            out_dir = Path(info_dict[pkey][self.output_dir_key])
            root_files = list(out_dir.glob("higgsCombine*.root"))
            if not root_files:
                return self.format_error(
                    error="no files found",
                    reason="glob for higgsCombine*.root returned no files",
                    context=f"looked in directory {str(out_dir)}",
                    suggestion="jobs may still be running for this result"
                )
            if self.expected_n_files>0 and (not len(root_files) == self.expected_n_files):
                return self.format_error(
                    error="wrong number of files",
                    reason=f"you expected {self.expected_n_files} files but there are {len(root_files)}",
                    context=f"primary_key={pkey}, looked in dir {str(output_dir)}"
                )
            matching_files = []
            for f in root_files:
                has_text = []
                for text in required_list:
                    has_text.append(text in f.name())
                if all(has_text):
                    matching_files.append(str(f))
                    
            info_dict[pkey][self.output_dir_key.replace("dir","files")] = matching_files

        file_written=_write_info_json(self.base_directory,info_dict)

        return json.dumps({'status':'ok'})
            
class ReadLimitOutputTool(BaseTool):
    """
    Reads from a root file to get the output of a limit or significance calculation performed with combine and saves the result to info.json.
    Note: limits run with method AsymptoticLimits will return all quantiles in one file.
    Anything else will return separate files for each quantile.
    So, for asymptotic limits you can run this tool once to get all quantiles. 
    For everything else, you will need to run this tool separately for each quantile.

    What is added to info.json is of the form:
    #for asymptotic limits:
    { <primary_key>: 
      { <output_key>: 
        { '0.025': <float>, '0.160': <float>, '0.500': <float>, '0.840': <float>, '0.975': <float>, '-1.00': <float> }
      }
    }
    #for other methods:
    { <primary_key>: 
      { <output_key>: 
        { <quantile>: <float> }
      }
    }

    Args: 
        primary_keys: a comma-separated list of the primary keys you wish to read results for, or "all" to read results for all primary keys
        root_file_key: the name of the secondary key which corresponds to the root file path
        output_key: the key name which will be used to store the limit output. Choose a short but descriptive name such as limit_asym or limit_toys.

    Returns (JSON):
        {"status": "ok"}

    """
    # ========== Runtime Fields ==========
    primary_keys: str = RuntimeField(
        description = 'a comma-separated list of the primary keys you wish to read results for, or "all" to read results for all primary keys'
    )
    root_file_key: str = RuntimeField(
        description = 'the name of the secondary key which corresponds to the root file path'
    )
    output_key: str = RuntimeField(
        description = 'the key name which will be used to store the limit output'
    )
    
    # ========== State Fields ==========
    base_directory: str = StateField(
        description = "working directory for file output"
    )
    
    # ========== run ==========
        
    def _run(self) -> str:

        info_dict = _load_info_json(self.base_directory)

        if self.primary_keys.lower() == 'all':
            primary_keys = info_dict.keys()
        else:
            primary_keys = _check_primary_keys(info_dict, self.primary_keys)#self.primary_keys.split(",")

        for pkey in primary_keys:
            if not self.root_file_key in info_dict[pkey]:
                return self.format_error(
                    error = "key error",
                    reason = f"the info.json file does not contain the secondary key {self.root_file_key} for primary key {pkey}",
                    context = f"available secondary keys for {pkey} are {info_dict[pkey].keys()}",
                    suggestion = "check that the root_file_key argument is correct"
                )
            root_file = Path(info_dict[pkey][self.root_file_key])
            print(root_file)
            root_file_dir = root_file.parent
            print(root_file_dir)
            root_file_name = root_file.name
            print(root_file_name)

            root_files_found = list(root_file_dir.glob(root_file_name))
            print(root_files_found)
            if len(root_files_found) > 1:
                return self.format_error(
                    error="found too many files",
                    reason=f"should find exactly one file matching pattern, instead found {len(root_files_found)}.",
                    context=f"root_file={root_file}, primary_key={pkey}",
                    suggestion="check that only one job ran in this directory"
                )
            if len(root_files_found)==0:
                return self.format_error(
                    error="file not found",
                    reason=f"did not find a root file matching pattern {root_file}",
                    context=f"primary_key={pkey}",
                    suggestion="check that a job ran to completion in this directory, and that the output file has not been moved or deleted"
                )
            
            root_file_full = root_files_found[0]
        
            # standard ROOT way of getting info from a tree. Makes a dict with quantiles as the keys and limits as the values. 
            limit_file = TFile.Open(str(root_file_full))
            limit_tree = limit_file.Get("limit")

            limit_dict = {}

            for quantile in limit_tree:
                quantStr = str(round(quantile.quantileExpected,3))
                limit_dict[quantStr] = quantile.limit

            # put the mass in too
            #limit_dict["mass"] = self.mass
            info_dict[pkey][self.output_key] = limit_dict

        file_written = _write_info_json(self.base_directory, info_dict)

        return json.dumps({"status": "ok"})

class CollectResultsTool(BaseTool):
    """
    Collects limit results from many json files and consolidates them into a single json file.

    If you have previously calculated limits for many masses and quantiles and the user is asking for a summary table or plot, this will be the first step.

    Args:
        individual_filenames: A comma separated list of the names of the json files containing results of individual limit calculations.
        root_file_directory: The directory where the output of the limit calculation is stored.
        all_limits_file: The name of the json file where you will write all of the limits, for example, limits_all.json.
        combine_method: The combine_method used to produce these limits.

    Returns (JSON):
        {"status": "ok", "output_file": "<name>", "limits_by_mass_and_quantile": "<dict>"}
    """

    # ========== Runtime Fields ==========
    individual_filenames: str = RuntimeField(
        description="A comma separated list of the names of the json files containing results of individual limit calculations."
    )
    root_file_directory: str = RuntimeField(
        description="The directory where the output of the limit calculation is stored"
    )
    all_limits_file: str = RuntimeField(
        default="limits_all.json",
        description="The name of the json file where you will write all of the limits, for example, limits_all.json."
    )
    combine_method: str = RuntimeField(
        description="The combine_method used to produce these limits."
    )

    # ========== State Fields ==========
    base_directory: str = StateField(
        description = "working directory for file output"
    )

    # ========== run ==========
        
    def _run(self) -> str:
        print(self.base_directory)
        out_path = _safe_path(self.base_directory, self.root_file_directory+"/"+self.all_limits_file)
        file_list = self.individual_filenames.split(",")

        # check that files exist, replace names with full paths
        missing_files = []
        for i,f in enumerate(file_list):
            this_file_full = _safe_path(self.base_directory, self.root_file_directory+"/"+f.strip())
            if not Path(this_file_full).exists():
                missing_files.append(this_file_full)
            file_list[i] = this_file_full
                
        if len(missing_files) > 0:    
            return self.format_error(
                error="Files do not exist",
                reason="At least one of the input json files does not exist",
                context="missing_files= " + ", ".join(missing_files),
                suggestion="Check that the correct file names were used."
            )

        limit_dict = {}

        # HybridNew will have one file per mass per quantile. AsymptoticLimits will have all quantiles in one file per mass.
        for filename in file_list:
            with open(filename,'r') as this_file:
                dict_this_file = json.load(this_file)

            mass = dict_this_file["mass"]
            if not mass in limit_dict.keys():
                limit_dict[mass] = {}
                
            quantiles = dict_this_file.keys()
            for q in quantiles:
                if q=="mass":
                    continue
                limit_dict[mass][q] = dict_this_file[q]

        out_path.write_text(json.dumps(limit_dict))

        return json.dumps(
            {"status": "ok", "output_file": str(out_path), "limits_by_mass_and_quantile": limit_dict}
        )

class PlotTestStatsFromRootFileTool(BaseTool):
    """
    Reads a root file generated with the HybridNew method and saves the plot of each test statistic distribution as a png and/or pdf file. Returns the path to the directory containing the plot files. Returns a formatted error if test_stat_distributions.root does not exist at the provided path. The command used to generate the input root file MUST be created with the HybridNew method, and MUST have included the options --saveHybridResult --saveToys.

    Args:
    file_type: Type of image file for plots. 'png' for .png files, 'pdf' for .pdf files, or 'both' to produce one png and one pdf of each plot.
    root_file: The root file to read, relative to the working directory.
    plot_dir: Directory in which to save the plots, relative to the working directory.
    container: True/False, will we run in a container?
    mass: the signal mass hypothesis, which is specified in the file name as mH[number].

    Returns (JSON):
    {"status": "ok", "plots_dir": <path>}
    """

    # ========== Runtime Fields ==========
    file_type: str = RuntimeField(
        default = "pdf",
        description = "Type of image file for plots. 'png' for .png files, 'pdf' for .pdf files, or 'both' to produce one png and one pdf of each plot."
    )
    root_file: str = RuntimeField(
        description = "The root file to read, relative to the working directory."
    )
    plot_dir: str = RuntimeField(
        default = "test_stat_plots",
        description = "Directory in which to save the plots, relative to the working directory."
    )
    container: bool = RuntimeField(
        default = False,
        description = "True/False, will we run in a container?"
    )
    mass: int = RuntimeField(
        description = "the signal mass hypothesis"
    )

    # ========== State Fields ==========
    base_directory: str = StateField(
        description = "working directory"
    )
    combine_directory: str = StateField(
        description = "/path/to/HiggsAnalysis/CombinedLimit",
        default = "/code/HiggsAnalysis/CombinedLimit" #
    )
    combine_container: str = StateField(
        description = "container containing CMS Combine, if using"
    )

    def _run(self)-> str:
        file_type = self.file_type.strip().lower()
        if file_type not in ("png", "pdf", "both"):
            return self.format_error(
                error="wrong file type specified",
                reason="the file_type argument can be 'pdf', 'png', or 'both'.",
                context=f"file_type={self.file_type}",
                suggestion="use 'pdf' or 'png' in the file_type argument, or 'both' to make one of each."
            )

        root_file = _safe_path(self.base_directory, self.root_file)
        if not root_file.exists():
            return self.format_error(
                error="file does not exist",
                reason=f"no file found named {self.root_file}",
                suggestion="check that the provided path is correct and relative to the working directory"
            )

        output_dir = _safe_path(self.base_directory, self.plot_dir)

        if not output_dir.exists():
            output_dir.mkdir(parents=True)

        plot_script = self.combine_directory + "/test/plotTestStatCLs.py"
        plot_cmd = f"python3 {plot_script} --poi r --val all --mass {self.mass} --input {Path(self.root_file).name}"

        if self.container:
            cmd_to_run = f"apptainer exec --no-home -B {self.base_directory} {self.combine_container} {plot_cmd}"
        else:
            cmd_to_run = plot_cmd
        cmd_file = output_dir / "cmd_testStatCLs.txt"
        cmd_file.write_text(cmd_to_run)

        root_file_dir = root_file.parent

        process = subprocess.run(cmd_to_run.split(),capture_output=True,text=True,cwd=root_file_dir)

        # save stderr and stdout for later reference
        output_lines = process.stdout.split("\n")
        std_out_file = root_file_dir / "std_out_plotTestStatCLs.txt"
        std_err_file = root_file_dir / "std_err_plotTestStatCLs.txt"
        std_out_file.write_text(process.stdout)
        std_err_file.write_text(process.stderr)

        output_file = root_file_dir / "test_stat_distributions.root"

        tfile = TFile.Open(str(output_file))
        canvas_names = tfile.GetListOfKeys()
            
        for cname in canvas_names:
            print(cname.GetName())
            c = tfile.Get(cname.GetName())
            
            save_name = cname.GetName().replace("qmu","testStatPlot")
            save_path = str(output_dir / save_name)
            if file_type in ("png", "both"):
                c.Print(save_path+".png")
            if file_type in ("pdf", "both"):
                c.Print(save_path+".pdf")

        return json.dumps({"status":"ok", "plots_dir": str(output_dir)})