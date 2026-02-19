# # Copyright (C) KonaAI - All Rights Reserved

from intelligence_base.utils.metadata import Metadata
from intelligence_base.utils.agent_models import FollowUpQuestion
from intelligence_base.utils.agent_models import ValueOperators

class ContextQuestionBuilder:
    """
    Builds follow-up questions required to collect Module and Submodule
    information. This class is stateless and does not mutate any model.
    """



    # ------------------------------------------------------------------
    # Module Question
    # ------------------------------------------------------------------
    def build_module_question(instance_id: str) -> FollowUpQuestion:
        """
        Create the module selection question using instance metadata.
        """
        metadata = Metadata(instance_id)
        modules = metadata.modules
        question = "Please specify the module you would like to query."

        return FollowUpQuestion(
            question=question,
            answer_options=modules,
            operator_options=[ValueOperators.EQUALS],
            multiple_selection=False,
            answer_operator=ValueOperators.EQUALS,
        )

    # ------------------------------------------------------------------
    # Submodule Question
    # ------------------------------------------------------------------
    def build_submodule_question(module: str, instance_id: str) -> FollowUpQuestion:
        """
        Create the submodule question for the selected module.

        Args:
            module (str): User-selected module.
        """
        metadata = Metadata(instance_id)
        submodules = metadata.get_submodule_names(module)

        question = (
            f"Please specify the transaction type for {module} you would like to query."
        )

        return FollowUpQuestion(
            question=question,
            answer_options=submodules,
            operator_options=[ValueOperators.EQUALS],
            multiple_selection=False,
            answer_operator=ValueOperators.EQUALS,
        )



