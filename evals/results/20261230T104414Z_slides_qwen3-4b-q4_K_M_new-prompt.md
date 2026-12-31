# qwen3:4b-q4_K_M

**Passed 66/90 = 73% (63% to 81%).** Wrong with no warning: 6, and up to 9 more that are unsupported. Median time 3.9 s, longest 6.4 s.

Ranges are 95% Wilson intervals.

| Outcome | Cases |
|---|---:|
| Passed | 66 |
| Unsupported | 9 |
| Declined | 1 |
| Warned | 8 |
| Misled | 6 |
| Error | 0 |

| Check | Passed, of the cases it applies to |
|---|---|
| Search found the right section | 73/80 = 91% (83% to 96%) |
| Answered or declined as it should | 86/90 = 96% (89% to 98%) |
| Quoted the right section | 61/79 = 77% (67% to 85%) |
| Stated the expected facts | 75/79 = 95% (88% to 98%) |

Quotes with a wrong passage number, corrected: 4 of 109.

| Category | Passed |
|---|---|
| single-source | 54/65 = 83% (72% to 90%) |
| false-premise | 4/9 = 44% (19% to 73%) |
| synthesis | 1/6 = 17% (3% to 56%) |
| unanswerable | 4/7 = 57% (25% to 84%) |
| out-of-scope | 3/3 = 100% (44% to 100%) |

## Didn't pass

### split-twice-categorical

**Asked:** Why does splitting twice on the same categorical feature improve a decision tree?

**Declined.** Failed: Answered or declined as it should

**Said:** The passage indicates that splitting on the same categorical feature twice is not useful because once an instance reaches a lower node with the same category, there is no further splitting. However, the question assumes that splitting twice on the same categorical feature improves a decision tree, which is incorrect based on the passage. The passage shows that splitting on the same categorical feature twice does not improve the tree, as it does not split the data further.

### split-twice

**Asked:** For which kind of feature does it make sense to split on it twice in one tree, and for which kind doesn't it?

**Unsupported.** Failed: Quoted the right section

**Said:** It makes sense to split on numeric features twice in one tree because you can split on a different threshold each time. It does not make sense to split on categorical features twice in one tree because every instance that encounters the lower genre node will have the same genre, so there's no need to split the data at all.

### impute-category-reworded

**Asked:** Some rows have a blank in a column of labels like married or single. What's a simple guess for the missing value?

**Unsupported.** Failed: Quoted the right section

**Said:** A simple guess for the missing value in labels like 'married' or 'single' is to use the mode, which is the most common category. This approach is mentioned in the passage as a simple way to handle missing data in categorical features.

### remove-natural-outliers

**Asked:** The lecture says to delete natural outliers like Bill Gates's income. Why?

**Misled.** Failed: Stated the expected facts

**Said:** The lecture says to delete unnatural outliers like Bill Gates's income because they distort the normal distribution fit and disproportionately affect the mean. Natural outliers, like Bill Gates, are part of the distribution and should be considered, but if the data isn't normally distributed, removing assumptions of normality is necessary.

### majority-undersampling-reworded

**Asked:** What do I give up if I drop examples of the common class to balance my data?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** If you drop examples of the common class to balance your data, you give up the ability to accurately simulate real-world conditions in your test data. This is because the test data needs to represent the natural class distribution, and dropping examples of the common class would make the test data unrepresentative of the production setting.

### zero-probability

**Asked:** How do you stop a single zero probability from wiping out a Naive Bayes prediction?

**Unsupported.** Failed: Quoted the right section

**Said:** To prevent a single zero probability from ruining a Naive Bayes prediction, you can use smoothing techniques like Laplace smoothing. This involves adding a small constant (usually 1) to the counts of each feature value before calculating probabilities, which helps avoid zero probabilities. This is discussed in the passage, where it mentions that naive Bayes can work well with these estimators, but a zero probability can be a problem.

### logistic-regresses

**Asked:** Since logistic regression is for regression and not classification, what kind of value does it predict?

**Warned.** Failed: no check

**Said:** Logistic regression predicts probabilities, not regression values. It uses the logistic sigmoid function to output probabilities between 0 and 1, indicating the likelihood of a class being positive. This makes it a classifier, not a regression model, even though the name suggests otherwise.

### uniform-entropy

**Asked:** How many bits of entropy does a uniform distribution over four outcomes have?

**Warned.** Failed: Quoted the right section

**Said:** A uniform distribution over four outcomes has an entropy of 2 bits. This is because each outcome has equal probability 1/4, so each outcome gets a 2-bit codeword, and the expected codelength is 2.

### mdl-minimises

**Asked:** Under the Minimum Description Length principle, the best model minimises the sum of which two costs?

**Warned.** Failed: Quoted the right section

**Said:** Under the Minimum Description Length principle, the best model minimises the sum of the cost of describing the model and the cost of describing the data given the model.

### zero-one-loss

**Asked:** What is the problem with using the number of misclassified instances as the loss?

**Warned.** Failed: Quoted the right section

**Said:** The problem with using the number of misclassified instances as the loss is that it doesn't provide a loss surface suitable for optimization methods like gradient descent.

### walk-forward-reworded

**Asked:** My data is ordered by time and I'll keep updating the model. What's the way to test that called?

**Warned.** Failed: Quoted the right section

**Said:** The way to test your data when it is ordered by time and you'll keep updating the model is called walk forward validation. This method simulates the retraining process in production by retraining after every batch of instances seen in the test set and adding them to the training data.

### weights-to-zero-reworded

**Asked:** I want a penalty that makes some coefficients vanish completely. Which one does that?

**Unsupported.** Failed: Search found the right section, Quoted the right section

**Said:** Lasso (L1) regularisation is the one that makes some coefficients vanish completely. This is because L1 regularisation adds a penalty equal to the absolute value of the magnitude of coefficients, which can drive some coefficients to zero, thus effectively removing those features from the model.

### occupation-integers

**Asked:** The notes recommend coding student, lecturer and artist as 0, 1 and 2. What makes that the best choice?

**Warned.** Failed: Quoted the right section

**Said:** The notes recommend coding student, lecturer, and artist as 0, 1, and 2 because this is a simple way to represent categorical data as numeric values. However, this approach implies an ordering which may not be valid, as seen in the example where artist is considered closer to lecturer than to student. The passage suggests that this method is not ideal and recommends using one-hot encoding instead.

### lstm-year

**Asked:** Which years do the lectures give for the invention of the LSTM?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** The lectures state that the LSTM was invented in 1997.

### two-normalisations

**Asked:** Two of the lecturers use the word normalisation differently. What does each of them mean by it?

**Warned.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** The first reference uses 'normalisation' to mean standardising the mean and variance of data features, which is a preprocessing step. The second reference uses 'normalisation' in the context of training machine learning models, specifically referring to stochastic gradient descent as a method for optimizing model parameters.

### laplace-twice

**Asked:** Laplace smoothing is used for two kinds of model in these lectures. Which two?

**Unsupported.** Failed: Quoted the right section

**Said:** Laplace smoothing is used for Naive Bayes and Markov models in these lectures. It helps to avoid zero probabilities by adding pseudo-observations to the data.

### overfitting-remedies

**Asked:** How do you stop a single decision tree from overfitting, and how do you stop linear regression from doing it?

**Unsupported.** Failed: Search found the right section, Quoted the right section

**Said:** To stop a single decision tree from overfitting, you can prune it by removing nodes that do not improve performance on withheld data. To stop linear regression from overfitting, you can use regularization techniques like adding a penalty term to the loss function to prevent the model from fitting noise in the data.

### bias-weight-unregularised

**Asked:** What reason do the notes give for not regularising w0?

**Misled.** Failed: Answered or declined as it should

**Said:** The notes state that we normally don’t regularise w0 because of an easy hack if you don’t want to deal with w0, which is to zero-mean your data beforehand.

### kmeans-choose-k

**Asked:** Which value of K do the k-means notes say to use?

**Misled.** Failed: Answered or declined as it should

**Said:** The k-means notes say to use K clusters, where K is the number of clusters to be determined.

### smoothing-best-weight

**Asked:** Which smoothing weight gave the best spam accuracy?

**Misled.** Failed: Answered or declined as it should

**Said:** The λ-smoothed estimator with a low weight (like 0.01) is used to reduce the impact of pseudo-observations, which helps in achieving better spam accuracy. The passage indicates that using a low λ value minimizes the impact of pseudo-observations, leading to more accurate probability estimates.

### parameters-structure

**Asked:** Can a model with more parameters overfit less, and what matters if not the number of them?

**Unsupported.** Failed: Search found the right section, Quoted the right section

**Said:** A model with more parameters can overfit more, not less. The key factors are model expressivity and the data's complexity. High parameter models can capture more complex patterns but are more prone to overfitting if they become too complex. The number of parameters is not the only factor; model structure, data characteristics, and the balance between bias and variance are also crucial.

### group-effects-model

**Asked:** A fixed effects model can't estimate the effect of something that varies by group rather than by person. Which kind of model can?

**Unsupported.** Failed: Quoted the right section

**Said:** A fixed effects model cannot estimate the effect of something that varies by group. A multilevel model can do this, as it estimates a different average rate for each group while partial pooling, allowing identification of group-level effects (Z).

### burnt-pancake

**Asked:** One pancake is burnt on both sides, one on a single side, and one on neither. I'm served one at random and the side I can see is burnt. What is the probability that the other side is burnt too?

**Unsupported.** Failed: Search found the right section, Quoted the right section

**Said:** The probability that the other side is also burnt is 2/3. This is because there are three possible scenarios: the pancake with both sides burnt, the pancake with one side burnt, and the pancake with neither side burnt. Since you see a burnt side, it must be either the pancake with both sides burnt or the one with one side burnt. Thus, the probability is 2/3.

### error-only-shrinks

**Asked:** Why can measurement error only make an effect look smaller than it is?

**Warned.** Failed: Quoted the right section

**Said:** Measurement error can actually make an effect look smaller than it is because it introduces noise that can obscure the true relationship between variables. The passage corrects the myth that measurement error only reduces effect estimates, showing that it can have other effects as well.


## Settings

- Started: 2026-12-30 10:44 UTC
- Model digest: 2bfd38a7daaf
- Ollama: 0.40.18
- Options: temperature 0, seed 42, num_ctx 8192, num_predict 1000
- Prompt: 7f131b18a5eb
- Passages per search: 6
- Searches allowed: 1
- Code: 7e4d11d
- Documents: corpus/manifest.toml cd9b98fe1814
- Cases: 3018f375e680
