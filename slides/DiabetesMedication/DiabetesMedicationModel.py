from collections import namedtuple
from BaseClasses.SDPModel import SDPModel

class DiabetesMedicationModel(SDPModel):
    """
    Sequential decision problem base class

    This class represents a base class for sequential decision problems.
    It provides methods for initializing the problem, resetting the state,
    performing a single step in the problem, and updating the time index.

    Attributes:
        State (namedtuple): Named tuple representing the state variables.
        Decision (namedtuple): Named tuple representing the decision variables.
        state_names (list): List of state variable names.
        decision_names (list): List of decision variable names.
        initial_state (State): Initial state of the problem.
        state (State): Current state of the problem.
        patient_distribution (State): The real distritubion of the patient.
        objective (float): Objective value of the problem.
        t (float): Current time index.
        T (float): Terminal time.
        prng (RandomState): Random number generator.
        episode_counter (int): Which set of historical data (episode) to be used.

    Methods:
        __init__: Initializes an instance of the SDPModel class.
        reset: Resets the SDPModel to its initial state.
        build_state: Sets the new state values using the provided information.
        build_decision: Builds a decision object using the provided information.
        exog_info_fn: Abstract method for generating exogenous information.
        transition_fn: Abstract method for computing the state transition.
        objective_fn: Abstract method for computing the objective value.
        update_t: Updates the value of the time index.
        step: Performs a single step in the sequential decision problem.
    """

    def __init__(
        self,
        state_names: list,
        S0: dict,
        S_real: dict,
        assumed_precision: dict,
        t0: float = 0,
        T: float = 5000,
        seed: int = 42,
    ) -> None:
        """
        Initializes an instance of the SDPModel class.

        Args:
            state_names (list): List of state variable names.
            S0 (dict): Initial state values.
            S_real (dict): Represent the real effect of the patient.
            assumed_precision (dict): Defines the expected presion by drug.
            t0 (float, optional): Initial time. Defaults to 0.
            T (float, optional): Terminal time. Defaults to 5_000.
            seed (int, optional): Seed for random number generation. Defaults to 42.
            exog_params (dict, optional): (Static) parameters to be used by the exogenuous information process.
            state_params (dict, optional): (Static) parameters to be used by the state transition function.
        """
        self.assumed_precision = assumed_precision
        
        self.medication_history = []

        PatientDistribution = namedtuple("PatientDistribution", state_names)
        self.patient_distribution = PatientDistribution(*[S_real[k] for k in state_names])

        state_names.append("n")
        S0["n"] = {k:0 for k in S0["mean"]}

        decision_names = ["medication"]
        super().__init__(state_names, decision_names, S0, t0, T, seed)



    def reset(self, reset_prng: bool = False):
        """
        Resets the SDPModel to its initial state.

        This method resets the state, objective, and time variables of the SDPModel
        to their initial values.

        Parameters:
            None

        Returns:
            None
        """
        self.medication_history = []
        super().reset(reset_prng)

    def exog_info_fn(self, decision):
        """
        Abstract method for generating exogenous information.

        This method should be implemented in the derived classes to generate
        the exogenous information based on the current decision.

        Args:
            decision (namedtuple): The current decision.

        Returns:
            dict: A dictionary containing the exogenous information.
        """
        drug = decision.medication
        valor = self.prng.normal(loc=self.patient_distribution.mean[drug],
                                 scale=self.patient_distribution.precision[drug] ** -0.5)
        return {"sugar_reduction": valor}

    def transition_fn(self, decision, exog_info: dict):
        """valor
        Abstract method for computing the state transition.

        This method should be implemented in the derived classes to compute
        the state transition based on the current state, decision, and exogenous information.

        Args:
            decision (namedtuple): The current decision.
            exog_info (dict): The exogenous information.

        Returns:
            dict: A dictionary containing the updated state variables.
        """
        drug = decision.medication
        mean = dict(self.state.mean)
        precision = dict(self.state.precision)
        n = dict(self.state.n)

        new_precision = precision[drug] + self.assumed_precision[drug]

        mean[drug] = (
            precision[drug] * mean[drug]
            + self.assumed_precision[drug] * exog_info["sugar_reduction"]
        ) / new_precision
        precision[drug] = new_precision

        n[drug] += 1

        return {"mean": mean, "precision": precision, "n": n}

    def objective_fn(self, decision, exog_info: dict):
        """
        Abstract method for computing the objective value.

        This method should be implemented in the derived classes to compute
        the objective value contribution based on the current state, decision,
        and exogenous information.

        Args:
            decision (namedtuple): The current decision.
            exog_info (dict): The exogenous information.

        Returns:
            float: The contribution to the objective.
        """
        return exog_info["sugar_reduction"]

    def is_finished(self):
        """
        Check if the model is finished. By default, the model runs until the end of the time horizon
        but the method can be overwritten to model episodic tasks where the time horizon ends earlier.

        Returns:
            bool: True if the run is finished, False otherwise.
        """
        if self.t >= self.T:
            return True
        if self.t < 10:
            return False
        return len(set(self.medication_history[-10:])) == 1

    def update_t(self):
        """
        Update the value of the time index t.
        """
        self.t += 1
        return self.t

    def step(self, decision):
        """
        Performs a single step in the sequential decision problem.

        Args:
            decision (namedtuple): The decision made at the current state.

        Returns:
            The new state after the step and a flag indicating if the episode is finished.
        """
        # Saving the result history
        self.medication_history.append(decision.medication)
        return super().step(decision)
